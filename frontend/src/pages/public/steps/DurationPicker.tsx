import type { DurationPrice } from "../../../api/publicApi";
import { Button } from "@/components/ui/button";
import { formatPrice, PAY_LATER_NOTE } from "../../../lib/format";

interface Props {
  durationPrices: DurationPrice[];
  currency: string;
  bookingType?: "free" | "prepay";
  onSelect: (dp: DurationPrice) => void;
}

/** Row text such as "45 min · $30.00", plus the pay-later note for free-type services. */
export function durationRowLabel(
  dp: DurationPrice,
  currency: string,
  bookingType?: "free" | "prepay",
): string {
  if (dp.hide_price || dp.price === null) return `${dp.duration_minutes} min · Price on request`;
  const base = `${dp.duration_minutes} min · ${formatPrice(dp.price, currency)}`;
  return bookingType === "free" && dp.price !== null && Number(dp.price) > 0 ? `${base} · ${PAY_LATER_NOTE}` : base;
}

export function DurationPicker({ durationPrices, currency, bookingType, onSelect }: Props) {
  return (
    <ul className="grid w-full gap-2 sm:grid-cols-2">
      {durationPrices.map((dp) => (
        <li key={dp.duration_minutes}>
          <Button
            type="button"
            variant="outline"
            onClick={() => onSelect(dp)}
            className="h-auto min-h-11 min-w-11 w-full justify-start whitespace-normal px-4 py-3 text-left text-base font-medium"
          >
            {durationRowLabel(dp, currency, bookingType)}
          </Button>
        </li>
      ))}
    </ul>
  );
}
