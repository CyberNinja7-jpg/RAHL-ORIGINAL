import { useEffect, useRef, useState } from "react";

// Real microphone loudness while "active". Audio stays in the browser:
// nothing is recorded, transcribed or sent anywhere.
export function useMicrophone(active, voiceRef, canvasRef) {
  const [mic, setMic] = useState("off"); // off | asking | on | blocked

  useEffect(() => {
    const canvas = canvasRef.current;
    const g = canvas?.getContext("2d");
    const flat = () => {
      if (!g) return;
      g.clearRect(0, 0, canvas.width, canvas.height);
      g.fillStyle = "#24507a";
      g.fillRect(0, canvas.height / 2 - 1, canvas.width, 2);
    };
    flat();
    if (!active) { setMic("off"); return; }

    let cancelled = false, stream, audio, frame;
    setMic("asking");

    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (cancelled) return stream.getTracks().forEach((t) => t.stop());
        audio = new AudioContext();
        const analyser = audio.createAnalyser();
        analyser.fftSize = 512;
        audio.createMediaStreamSource(stream).connect(analyser);
        const samples = new Uint8Array(analyser.fftSize);
        setMic("on");

        const draw = () => {
          frame = requestAnimationFrame(draw);
          analyser.getByteTimeDomainData(samples);
          let sum = 0;
          for (const s of samples) sum += ((s - 128) / 128) ** 2;
          voiceRef.current.level = Math.min(1, Math.sqrt(sum / samples.length) * 6);
          if (!g) return;
          const { width, height } = canvas;
          g.clearRect(0, 0, width, height);
          g.strokeStyle = "#4fe6ff";
          g.lineWidth = 2;
          g.beginPath();
          samples.forEach((s, i) => {
            const x = (i / (samples.length - 1)) * width;
            const y = height / 2 + ((s - 128) / 128) * height * 1.4;
            i ? g.lineTo(x, y) : g.moveTo(x, y);
          });
          g.stroke();
        };
        draw();
      } catch {
        if (!cancelled) setMic("blocked");
      }
    })();

    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((t) => t.stop());
      audio?.close();
      voiceRef.current.level = 0;
      flat();
    };
  }, [active, voiceRef, canvasRef]);

  return mic;
}
