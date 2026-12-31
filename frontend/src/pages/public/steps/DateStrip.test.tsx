import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import DateStrip from './DateStrip';

describe('DateStrip', () => {
  it('renders 28 buttons, disables unavailable, ignores their clicks', () => {
    const onSelect = vi.fn();
    render(
      <DateStrip from="2025-01-30" available={['2025-01-31']} selected="2025-01-31" onSelect={onSelect} />,
    );
    const buttons = screen.getAllByRole('button');
    expect(buttons).toHaveLength(28);
    const off = buttons.find((b) => b.getAttribute('data-date') === '2025-01-30')!;
    expect(off.getAttribute('aria-disabled')).toBe('true');
    fireEvent.click(off);
    expect(onSelect).not.toHaveBeenCalled();
    const on = buttons.find((b) => b.getAttribute('data-date') === '2025-01-31')!;
    expect(on.getAttribute('aria-disabled')).toBeNull();
    expect(on.getAttribute('aria-pressed')).toBe('true');
    expect(on.className).toContain('min-h-[44px]');
    expect(on.className).toContain('min-w-[44px]');
    fireEvent.click(on);
    expect(onSelect).toHaveBeenCalledWith('2025-01-31');
    // month shown on first button and on the 1st
    expect(buttons.find((b) => b.getAttribute('data-date') === '2025-02-01')!.textContent).toContain('Feb');
  });
});
