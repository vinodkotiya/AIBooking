import { Link2, ShieldCheck, Smartphone, Sparkles } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const FEATURES = [
  {
    title: "One beautiful booking link",
    body: "Customers pick a time on their phone. No back-and-forth texts.",
    Icon: Link2,
    ai: false,
  },
  {
    title: "Mobile-first & fast",
    body: "Looks great and loads fast on any phone.",
    Icon: Smartphone,
    ai: false,
  },
  {
    title: "Smart buffers & no double booking",
    body: "Automatic buffer time between appointments. Zero conflicts.",
    Icon: ShieldCheck,
    ai: false,
  },
  {
    title: "AI Booking Assistant",
    body: "Customers can book by chatting (ChatGPT-style). Your AI checks availability and confirms the booking for you.",
    Icon: Sparkles,
    ai: true,
  },
];

export default function FeatureList() {
  return (
    <section aria-labelledby="features-heading" className="bg-background">
      <div className="mx-auto w-full max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
        <h2 id="features-heading" className="text-center text-3xl font-extrabold text-foreground sm:text-4xl">
          Everything you need to take bookings
        </h2>
        <ul className="mt-10 grid gap-6 sm:grid-cols-2">
          {FEATURES.map(({ title, body, Icon, ai }) => (
            <li key={title}>
              <Card
                className={cn(
                  "h-full",
                  ai && "border-teal-600/40 bg-teal-500/10 ring-1 ring-teal-600/30",
                )}
              >
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <span
                      className={cn(
                        "flex size-10 items-center justify-center rounded-lg",
                        ai ? "bg-teal-700 text-white" : "bg-primary/10 text-primary",
                      )}
                    >
                      <Icon className="size-5" aria-hidden="true" />
                    </span>
                    {ai && (
                      <span className="rounded-full bg-teal-700 px-2.5 py-0.5 text-xs font-semibold text-white">
                        New
                      </span>
                    )}
                  </div>
                  <CardTitle className="mt-2 text-lg">
                    <h3>{title}</h3>
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-muted-foreground">{body}</CardContent>
              </Card>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
