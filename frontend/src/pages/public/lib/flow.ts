export type Step =
  | "provider"
  | "service"
  | "duration"
  | "slot"
  | "details"
  | "confirmation"
  | "empty";

const ORDER: Step[] = ["provider", "service", "duration", "slot", "details", "confirmation"];

export function initialStep(providers: { id: string }[]): Step {
  if (providers.length === 0) return "empty";
  if (providers.length === 1) return "service";
  return "provider";
}

export interface FlowInput {
  providerCount: number;
  /** null = not loaded yet. */
  serviceCount: number | null;
}

export interface FlowPlan {
  /** Steps for the step indicator. */
  steps: Step[];
  skipService: boolean;
  /** null = no Back control on the duration step. */
  backFromDuration: Step | null;
}

export function resolveFlow(i: FlowInput): FlowPlan {
  const hasProvider = i.providerCount > 1;
  const skipService = i.serviceCount === 1;
  const steps: Step[] = [];
  if (hasProvider) steps.push("provider");
  if (!skipService) steps.push("service");
  steps.push("duration", "slot", "details");
  const backFromDuration: Step | null = !skipService ? "service" : hasProvider ? "provider" : null;
  return { steps, skipService, backFromDuration };
}

/** The Lookup box shows on the provider and service steps; on duration only when it is the first step. */
export function showLookup(step: Step, steps: Step[]): boolean {
  if (step === "provider" || step === "service") return true;
  return step === "duration" && steps[0] === "duration";
}

/** Next step in the fixed order. "confirmation" and "empty" are terminal. */
export function nextStep(s: Step): Step {
  const i = ORDER.indexOf(s);
  if (i < 0 || i === ORDER.length - 1) return s;
  return ORDER[i + 1];
}
