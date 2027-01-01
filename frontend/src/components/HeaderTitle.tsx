import { useState } from "react";

/** Header title: optional tenant logo (hidden on load error) before the business name. */
export function HeaderTitle({ name, logoUrl }: { name: string; logoUrl?: string | null }) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const showLogo = !!logoUrl && failedUrl !== logoUrl;
  return (
    <span className="flex min-w-0 items-center gap-2">
      {showLogo && (
        <img
          src={logoUrl}
          alt={name}
          className="h-8 sm:h-10 w-auto object-contain"
          onError={() => setFailedUrl(logoUrl)}
        />
      )}
      <span className="block truncate text-lg font-semibold">{name}</span>
    </span>
  );
}
