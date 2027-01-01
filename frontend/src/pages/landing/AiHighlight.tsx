import { Bot, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CTA_CLASS } from "./cta";

export default function AiHighlight({ onEnable }: { onEnable: () => void }) {
  return (
    <section id="ai-booking" aria-labelledby="ai-heading" className="scroll-mt-4 bg-teal-900 text-white">
      <div className="mx-auto grid w-full max-w-5xl items-center gap-10 px-4 py-16 sm:px-6 md:grid-cols-2 lg:px-8">
        <div>
          <p className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-sm font-semibold">
            <Sparkles className="size-4" aria-hidden="true" />
            AI Booking
          </p>
          <h2 id="ai-heading" className="mt-4 text-3xl font-extrabold sm:text-4xl">
            Your customers can now book by just talking
          </h2>
          <p className="mt-4 text-teal-50/90">
            Your AI checks real availability, offers times, and confirms the booking, automatically.
          </p>
          <p className="mt-4 text-teal-50/90">
            Works with modern AI chat tools. You stay in control. The calendar stays accurate.
          </p>
          <Button
            type="button"
            size="lg"
            onClick={onEnable}
            className={`${CTA_CLASS} mt-6 bg-white text-teal-900 hover:bg-teal-50 dark:bg-white dark:text-teal-900 dark:hover:bg-teal-50`}
          >
            Enable AI Booking (Free)
          </Button>
        </div>

        <div className="space-y-3" aria-label="Example AI chat">
          <p className="text-sm text-teal-100">Imagine a customer messaging:</p>
          <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-white px-4 py-3 text-teal-950">
            “Book me 30 minutes this Thursday morning.”
          </div>
          <div className="flex max-w-[90%] items-start gap-2">
            <span className="mt-1 flex size-8 shrink-0 items-center justify-center rounded-full bg-teal-500">
              <Bot className="size-4" aria-hidden="true" />
            </span>
            <div className="rounded-2xl rounded-bl-sm bg-white/15 px-4 py-3">
              Thursday has 9:00, 9:30 and 11:00 open. Which works best?
            </div>
          </div>
          <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-white px-4 py-3 text-teal-950">
            “9:30, please.”
          </div>
          <div className="flex max-w-[90%] items-start gap-2">
            <span className="mt-1 flex size-8 shrink-0 items-center justify-center rounded-full bg-teal-500">
              <Bot className="size-4" aria-hidden="true" />
            </span>
            <div className="rounded-2xl rounded-bl-sm bg-white/15 px-4 py-3">
              Done. You are booked for Thursday at 9:30 AM. ✅
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
