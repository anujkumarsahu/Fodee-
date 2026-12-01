import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";

interface BarcodeDetectorLike { detect(src: CanvasImageSource): Promise<{ rawValue: string }[]> }
declare global { interface Window { BarcodeDetector?: new (o: { formats: string[] }) => BarcodeDetectorLike } }

export const canScanQr = () => typeof window !== "undefined" && !!window.BarcodeDetector && !!navigator.mediaDevices?.getUserMedia;

/** Camera QR scanner using the browser's BarcodeDetector. Progressive enhancement: callers fall back to typing the code. */
export function QrScanner({ onResult, onClose }: { onResult: (value: string) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let stream: MediaStream | undefined, stop = false;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        if (!video.current) return;
        video.current.srcObject = stream; await video.current.play();
        const det = new window.BarcodeDetector!({ formats: ["qr_code"] });
        const tick = async () => {
          if (stop || !video.current) return;
          try { const r = await det.detect(video.current); if (r[0]?.rawValue) { onResult(r[0].rawValue); return; } } catch { /* frame not ready */ }
          requestAnimationFrame(tick);
        };
        tick();
      } catch { setError("Camera isn't available. Type the code from your table instead."); }
    })();
    return () => { stop = true; stream?.getTracks().forEach((t) => t.stop()); };
  }, [onResult]);
  return (
    <div className="space-y-3">
      {error ? <p role="alert" className="field-error">{error}</p> : <video ref={video} muted playsInline className="aspect-square w-full rounded-2xl bg-black object-cover" aria-label="Camera preview" />}
      <Button variant="outline" className="w-full" onClick={onClose}>Cancel</Button>
    </div>
  );
}
