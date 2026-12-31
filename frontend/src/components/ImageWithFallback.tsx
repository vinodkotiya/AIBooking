import { useState } from "react";

interface Props {
  src?: string | null;
  alt: string;
  className?: string;
}

/** Image that swaps to a placeholder when the URL is missing or fails to load. */
export function ImageWithFallback({ src, alt, className = "" }: Props) {
  const [failed, setFailed] = useState(false);
  if (!src || failed) {
    return (
      <div
        role="img"
        aria-label={`${alt} (image unavailable)`}
        data-testid="image-placeholder"
        className={`flex items-center justify-center bg-muted text-muted-foreground ${className}`}
      >
        <span aria-hidden="true">No image</span>
      </div>
    );
  }
  return <img src={src} alt={alt} className={className} onError={() => setFailed(true)} />;
}
