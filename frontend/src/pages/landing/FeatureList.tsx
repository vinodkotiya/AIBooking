const FEATURES = [
  {
    title: "Share a link",
    body: "Give every business its own booking link. Customers open it and pick a time.",
  },
  {
    title: "Mobile-first booking",
    body: "A clean, fast experience on phones, tablets, and desktops.",
  },
  {
    title: "Buffers & no double booking",
    body: "Add breathing room between appointments. A time slot can only be booked once.",
  },
  {
    title: "Multi-tenant",
    body: "Many businesses on one service, each with its own services, providers, and hours.",
  },
];

export default function FeatureList() {
  return (
    <section aria-labelledby="features-heading" className="bg-white">
      <div className="mx-auto w-full max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
        <h2 id="features-heading" className="text-center text-3xl font-bold text-slate-900">
          Everything you need to take bookings
        </h2>
        <ul className="mt-10 grid gap-6 sm:grid-cols-2">
          {FEATURES.map((f) => (
            <li key={f.title} className="rounded-xl border border-slate-200 p-6 shadow-sm">
              <h3 className="text-lg font-semibold text-slate-900">{f.title}</h3>
              <p className="mt-2 text-slate-600">{f.body}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
