import AuthButtons from "./AuthButtons";

export default function Hero() {
  return (
    <section className="bg-gradient-to-b from-primary/10 to-background">
      <div className="mx-auto w-full max-w-5xl px-4 py-16 text-center sm:px-6 sm:py-24 lg:px-8">
        <h1 className="text-4xl font-bold tracking-tight text-foreground sm:text-5xl lg:text-6xl">
          Easy scheduling,{" "}
          <span className="bg-gradient-to-r from-primary to-primary/60 bg-clip-text text-transparent">
            made for your business
          </span>
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg text-muted-foreground">
          Share one link and let customers book a time that works. No back and forth, no double
          bookings, and it looks great on any phone.
        </p>
        <div className="mx-auto mt-8 flex max-w-md flex-col items-stretch sm:items-center">
          <AuthButtons />
          <p className="mt-4 text-sm font-medium text-foreground">Free to use</p>
        </div>
      </div>
    </section>
  );
}
