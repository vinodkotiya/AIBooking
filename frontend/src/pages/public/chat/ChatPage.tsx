import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Send, Sparkles } from "lucide-react";
import { ApiError, NotFoundError, RateLimitError } from "@/api/client";
import { sendChat, type ChatTurn } from "@/api/agentApi";
import { getTenant, type PublicTenant } from "@/api/publicApi";
import { AppHeader } from "@/components/AppHeader";
import { ErrorAlert } from "@/components/ErrorAlert";
import { HeaderTitle } from "@/components/HeaderTitle";
import { LoadingState } from "@/components/LoadingState";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { TenantScope } from "@/theme";

const MAX_CHARS = 500;
const MAX_HISTORY = 10;
const SUGGESTIONS = ["Book an appointment", "What services do you offer?", "Reschedule or cancel a booking"];

export function chatErrorMessage(e: unknown): string {
  if (e instanceof RateLimitError) return "You are sending messages too quickly. Please wait a moment.";
  if (e instanceof ApiError && e.status === 503) return "The assistant is not available right now. Please use the booking form instead.";
  if (e instanceof ApiError && e.status === 502) return "The assistant is temporarily unavailable. Please try again.";
  return "Something went wrong. Please try again.";
}

export default function ChatPage() {
  const { slug = "" } = useParams();
  const [tenant, setTenant] = useState<PublicTenant | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [ended, setEnded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    getTenant(slug, ctrl.signal)
      .then(setTenant)
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setLoadError(e instanceof NotFoundError ? "Business not found" : "Something went wrong. Please try again.");
      });
    return () => ctrl.abort();
  }, [slug]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns, busy]);

  async function send(raw: string) {
    const message = raw.trim().slice(0, MAX_CHARS);
    if (!message || busy || ended) return;
    const history = turns.slice(-MAX_HISTORY);
    setTurns((t) => [...t, { role: "user", content: message }]);
    setText("");
    setError(null);
    setBusy(true);
    try {
      const res = await sendChat(slug, { message, conversation_id: conversationId, history });
      setConversationId(res.conversation_id);
      setTurns((t) => [...t, { role: "assistant", content: res.reply }]);
      if (res.ended) setEnded(true);
    } catch (e) {
      setError(chatErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(text);
  }

  if (loadError) return <ErrorAlert message={loadError} className="m-4" />;
  if (!tenant) return <LoadingState className="p-8" />;

  return (
    <TenantScope theme={tenant.theme} className="flex h-dvh flex-col bg-muted/40 text-foreground">
      <AppHeader
        title={<HeaderTitle name={tenant.name} logoUrl={tenant.logo_url} />}
        right={
          <Button asChild variant="ghost" className="min-h-11 min-w-11">
            <Link to={`/book/${slug}`}>Booking form</Link>
          </Button>
        }
      />
      <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col overflow-hidden p-3 sm:p-4">
        <div
          className="flex-1 space-y-3 overflow-y-auto pb-2"
          role="log"
          aria-live="polite"
          aria-label="Conversation"
        >
          <Bubble role="assistant">
            <span className="mb-1 flex items-center gap-1 text-xs font-medium text-muted-foreground">
              <Sparkles className="size-3" aria-hidden="true" /> AI booking assistant
            </span>
            Hi! I can help you book, reschedule or cancel an appointment with {tenant.name}. What would you like
            to do?
          </Bubble>
          {turns.length === 0 && (
            <div className="flex flex-wrap gap-2">
              {SUGGESTIONS.map((s) => (
                <Button key={s} type="button" variant="outline" className="min-h-11" onClick={() => void send(s)}>
                  {s}
                </Button>
              ))}
            </div>
          )}
          {turns.map((t, i) => (
            <Bubble key={i} role={t.role}>
              {t.content}
            </Bubble>
          ))}
          {busy && (
            <Bubble role="assistant">
              <span role="status" className="text-muted-foreground">Thinking…</span>
            </Bubble>
          )}
          {error && <ErrorAlert message={error} />}
          <div ref={endRef} />
        </div>
        {ended && (
          <p role="status" className="pt-2 text-sm text-muted-foreground">
            This chat has ended. <Link className="text-primary underline" to={`/book/${slug}`}>Use the booking form</Link>.
          </p>
        )}
        <form onSubmit={onSubmit} className="flex gap-2 pt-2">
          <Input
            aria-label="Your message"
            value={text}
            maxLength={MAX_CHARS}
            disabled={ended}
            onChange={(e) => setText(e.target.value)}
            placeholder="Type your message…"
            className="min-h-11 flex-1"
            autoComplete="off"
          />
          <Button type="submit" className="min-h-11 min-w-11" disabled={busy || ended || !text.trim()} aria-label="Send">
            <Send className="size-4" aria-hidden="true" />
          </Button>
        </form>
      </main>
    </TenantScope>
  );
}

function Bubble({ role, children }: { role: "user" | "assistant"; children: React.ReactNode }) {
  return (
    <div className={cn("flex", role === "user" ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-4 py-2 text-sm",
          role === "user"
            ? "rounded-br-sm bg-primary text-primary-foreground"
            : "rounded-bl-sm border bg-card text-card-foreground",
        )}
      >
        {children}
      </div>
    </div>
  );
}
