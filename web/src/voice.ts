import { useState } from "react";
import { api } from "./api";

// Voice only produces text for a box. The person reads it, fixes it and sends it.
export function useDictation(onText: (said: string) => void, onError: (message: string) => void, onBusy: (busy: boolean) => void = () => {}) {
  const [recording, setRecording] = useState<MediaRecorder | null>(null);
  const toggle = async () => {
    if (recording) { recording.stop(); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream), chunks: Blob[] = [];
      rec.ondataavailable = (ev) => chunks.push(ev.data);
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setRecording(null); onBusy(true);
        try { onText(await api.transcribe(new Blob(chunks, { type: rec.mimeType }), navigator.language)); }
        catch (err) { onError(`${(err as Error).message}. You can type instead.`); }
        finally { onBusy(false); }
      };
      rec.start(); setRecording(rec);
    } catch { onError("The microphone is not available. You can type instead."); }
  };
  return { recording: !!recording, toggle, supported: typeof MediaRecorder !== "undefined" };
}
