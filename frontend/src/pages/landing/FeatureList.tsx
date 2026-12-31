import { CalendarCheck, Link2, Smartphone, Store } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const FEATURES = [
  {
    title: "Share a link",
    body: "Give every business its own booking link. Customers open it and pick a time.",
    Icon: Link2,
  },
  {
    title: "Mobile-first booking",
    body: "A clean, fast experience on phones, tablets, and desktops.",
    Icon: Smartphone,
  },
  {
    title: "Buffers & no double booking",
    body: "Add breathing room between appointments. A time slot can only be booked once.",
    Icon: CalendarCheck,
  },
  {
    title: "Multi-tenant",
    body: "Many businesses on one service, each with its own services, providers, and hours.",
    Icon: Store,
  },
];

export default function FeatureList() {
  return (
    <section aria-labelledby="features-heading" className="bg-background">
      <div className="mx-auto w-full max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
        <h2 id="features-heading" className="text-center text-3xl font-bold text-foreground">
          Everything you need to take bookings
        </h2>
        <ul className="mt-10 grid gap-6 sm:grid-cols-2">
          {FEATURES.map(({ title, body, Icon }) => (
            <li key={title}>
              <Card className="h-full">
                <CardHeader>
                  <span className="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
                    <Icon className="size-5" aria-hidden="true" />
                  </span>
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
