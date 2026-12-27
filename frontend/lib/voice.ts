/** Microphone and speaker handling for a hands-free spoken conversation. */

const QUIET_AFTER_SPEECH_MS = 900;
const GIVE_UP_WITHOUT_SPEECH_MS = 20000;
const LONGEST_TURN_MS = 25000;

export type ListenOptions = {
  quietAfterSpeechMs?: number;
  giveUpWithoutSpeechMs?: number;
  longestTurnMs?: number;
  minSpeechMs?: number;
  onProgress?: (info: { elapsedMs: number; silenceMs: number; spoke: boolean }) => void;
};

export class VoiceSession {
  /** Current loudness 0–1; the agent face reads this every frame. */
  level = { current: 0 };
  private context = new AudioContext();
  private stream: MediaStream | null = null;
  private stopCurrent: (() => void) | null = null;
  private closed = false;

  /** Call from a tap or key press, so the browser lets this session make sound. */
  wake() {
    this.context.resume();
  }

  async open() {
    // Some browsers leave resume() pending if called outside a direct click gesture;
    // don't let that hang the interview on "Opening microphone…".
    await Promise.race([
      this.context.resume().catch(() => {}),
      new Promise((resolve) => setTimeout(resolve, 400)),
    ]);
    if (this.closed) return;
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    if (this.closed) this.close();
  }

  private meter(source: AudioNode) {
    const analyser = this.context.createAnalyser();
    analyser.fftSize = 1024;
    source.connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    return { analyser, read: () => { analyser.getFloatTimeDomainData(data); return Math.sqrt(data.reduce((sum, x) => sum + x * x, 0) / data.length); } };
  }

  /** Record one spoken turn. Resolves to null if nobody said anything. */
  listen(options: ListenOptions = {}): Promise<Blob | null> {
    const quietAfterSpeechMs = options.quietAfterSpeechMs ?? QUIET_AFTER_SPEECH_MS;
    const giveUpWithoutSpeechMs = options.giveUpWithoutSpeechMs ?? GIVE_UP_WITHOUT_SPEECH_MS;
    const longestTurnMs = options.longestTurnMs ?? LONGEST_TURN_MS;
    const minSpeechMs = options.minSpeechMs ?? 150;
    return new Promise((resolve, reject) => {
      if (!this.stream) return reject(new Error("The microphone is not open."));
      const source = this.context.createMediaStreamSource(this.stream);
      const { read } = this.meter(source);
      const recorder = new MediaRecorder(this.stream);
      const chunks: Blob[] = [];
      const started = Date.now();
      let floor = 0.01;
      let loudMs = 0;
      let lastLoud = 0;
      let spoke = false;

      const timer = setInterval(() => {
        const rms = read();
        this.level.current = Math.min(1, rms * 7);
        const threshold = Math.max(0.018, floor * 3);
        const now = Date.now();
        if (rms > threshold) {
          loudMs += 50;
          lastLoud = now;
          if (loudMs >= minSpeechMs) spoke = true;
        } else {
          floor = floor * 0.95 + Math.min(rms, 0.05) * 0.05;
          if (!spoke) loudMs = 0;
        }
        const elapsedMs = now - started;
        const silenceMs = spoke ? now - lastLoud : 0;
        options.onProgress?.({ elapsedMs, silenceMs, spoke });
        if (spoke && (silenceMs > quietAfterSpeechMs || elapsedMs > longestTurnMs)) finish();
        else if (!spoke && elapsedMs > giveUpWithoutSpeechMs) finish();
      }, 50);

      const finish = () => {
        clearInterval(timer);
        this.stopCurrent = null;
        this.level.current = 0;
        if (recorder.state !== "inactive") recorder.stop();
      };
      recorder.ondataavailable = (e) => chunks.push(e.data);
      recorder.onstop = () => {
        source.disconnect();
        resolve(spoke && !this.closed ? new Blob(chunks, { type: recorder.mimeType }) : null);
      };
      recorder.start();
      // "Send now" treats whatever has been heard as the question.
      this.stopCurrent = () => { spoke = spoke || loudMs > 0; finish(); };
    });
  }

  /** Speak an answer aloud, driving the level from the real audio. */
  async play(url: string): Promise<void> {
    let buffer: AudioBuffer | null = null;
    try {
      buffer = await this.context.decodeAudioData(await (await fetch(url)).arrayBuffer());
    } catch {
      /* fall back to the browser's own player below */
    }
    if (this.closed) return;
    return new Promise((resolve) => {
      if (!buffer) {
        const player = new Audio(url);
        const done = () => { this.stopCurrent = null; resolve(); };
        this.stopCurrent = () => { player.pause(); done(); };
        player.onended = done;
        player.onerror = done;
        player.play().catch(done);
        return;
      }
      const source = this.context.createBufferSource();
      source.buffer = buffer;
      const { analyser, read } = this.meter(source);
      analyser.connect(this.context.destination);
      const timer = setInterval(() => (this.level.current = Math.min(1, read() * 5)), 40);
      source.onended = () => {
        clearInterval(timer);
        this.stopCurrent = null;
        this.level.current = 0;
        resolve();
      };
      this.stopCurrent = () => source.stop();
      source.start();
    });
  }

  /**
   * Play a reply sentence by sentence as it arrives. Each frame is a whole sentence (4-byte length,
   * then 16-bit PCM at 24 kHz), so a slow network pauses between sentences and never inside a word.
   */
  async playStream(response: Response, onStart?: () => void): Promise<void> {
    const reader = response.body!.getReader();
    const gain = this.context.createGain();
    const { analyser, read } = this.meter(gain);
    analyser.connect(this.context.destination);
    const timer = setInterval(() => (this.level.current = Math.min(1, read() * 5)), 40);
    const sources: AudioBufferSourceNode[] = [];
    let stopped = false;
    let done: () => void = () => {};
    const ended = new Promise<void>((resolve) => (done = resolve));
    this.stopCurrent = () => {
      stopped = true;
      reader.cancel().catch(() => {});
      sources.forEach((s) => s.stop());
      done();
    };

    let at = 0;
    let held: Uint8Array = new Uint8Array(0);
    const queue = () => {
      while (held.length >= 4) {
        const size = new DataView(held.buffer, held.byteOffset, 4).getUint32(0, true);
        if (held.length < 4 + size) return;
        const view = new DataView(held.buffer, held.byteOffset + 4, size);
        const samples = size >> 1;
        held = held.slice(4 + size);
        if (!samples) continue;
        const buffer = this.context.createBuffer(1, samples, 24000);
        const channel = buffer.getChannelData(0);
        for (let i = 0; i < samples; i++) channel[i] = view.getInt16(i * 2, true) / 32768;
        const source = this.context.createBufferSource();
        source.buffer = buffer;
        source.connect(gain);
        at = Math.max(at, this.context.currentTime + 0.05);
        source.start(at);
        at += buffer.duration;
        sources.push(source);
        if (sources.length === 1) onStart?.();
      }
    };

    try {
      while (!stopped) {
        const { value, done: finished } = await reader.read();
        if (finished) break;
        const joined = new Uint8Array(held.length + value.length);
        joined.set(held);
        joined.set(value, held.length);
        held = joined;
        queue();
      }
      if (!stopped) {
        // The last sentence may still be playing, or may already have ended.
        const left = (at - this.context.currentTime) * 1000;
        if (sources.length && left > 0) setTimeout(done, left + 50);
        else done();
      }
      await ended;
    } catch (e) {
      if (!stopped) throw new Error("The voice was cut off. The words are written below.");
    } finally {
      clearInterval(timer);
      this.stopCurrent = null;
      this.level.current = 0;
      gain.disconnect();
    }
  }

  /** End the current listening or speaking turn early. */
  skip() {
    this.stopCurrent?.();
  }

  close() {
    this.closed = true;
    this.skip();
    this.stream?.getTracks().forEach((t) => t.stop());
    if (this.context.state !== "closed") this.context.close();
  }
}
