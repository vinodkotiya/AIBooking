import AuthButtons from "./AuthButtons";

export default function Hero() {
  return (
    <section className="bg-gradient-to-b from-indigo-50 to-white">
      <div className="mx-auto w-full max-w-5xl px-4 py-16 text-center sm:px-6 sm:py-24 lg:px-8">
        <h1 className="text-4xl font-bold tracking-tight text-slate-900 sm:text-5xl lg:text-6xl">
          Easy scheduling, <span className="text-indigo-600">made for your business</span>
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg text-slate-600">
          Share one link and let customers book a time that works. No back and forth, no double
          bookings, and it looks great on any phone.
        </p>
        <div className="mx-auto mt-8 flex max-w-md flex-col items-stretch sm:items-center">
          <AuthButtons />
          <p className="mt-4 text-sm font-medium text-slate-700">Free to use</p>
        </div>
      </div>
    </section>
  );
}
