import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { isEnabled, rangeDates } from '../lib/dates';

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

interface Props {
  from: string;
  count?: number;
  available: string[];
  selected: string | null;
  onSelect: (date: string) => void;
}

export default function DateStrip({ from, count = 28, available, selected, onSelect }: Props) {
  const dates = rangeDates(from, count);
  return (
    <div role="group" aria-label="Choose a date" className="flex flex-wrap gap-2">
      {dates.map((date, i) => {
        const [y, m, d] = date.split('-').map(Number);
        const weekday = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
        const enabled = isEnabled(date, available);
        const isSelected = date === selected;
        const showMonth = i === 0 || d === 1;
        const style = !enabled
          ? 'cursor-not-allowed bg-muted text-muted-foreground line-through opacity-50 hover:bg-muted hover:text-muted-foreground'
          : '';
        return (
          <Button
            key={date}
            type="button"
            variant={isSelected && enabled ? 'default' : 'outline'}
            data-date={date}
            aria-disabled={enabled ? undefined : 'true'}
            aria-pressed={isSelected}
            aria-label={`${weekday} ${MONTHS[m - 1]} ${d}`}
            className={cn(
              'h-auto min-h-[44px] min-w-[44px] flex-col gap-0 rounded-full px-3 py-1 leading-tight',
              style,
            )}
            onClick={() => {
              if (enabled) onSelect(date);
            }}
          >
            {showMonth && <span className="text-xs">{MONTHS[m - 1]}</span>}
            <span className="text-xs">{weekday}</span>
            <span className="font-semibold">{d}</span>
          </Button>
        );
      })}
    </div>
  );
}
