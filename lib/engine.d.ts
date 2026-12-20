export interface TempoEvent {
  id: number;
  title: string;
  kind: string;
  start: string;
  end: string;
  recurrence: string;
  done: boolean;
}

export interface TempoState {
  events: TempoEvent[];
  preferences: Record<string, string | number>;
  approvals: {
    id: number;
    action: string;
    risk: string;
    consequence: string;
    status: string;
    expires: string;
  }[];
  followups: { text: string; status: string }[];
  nextId: number;
}

export interface HandleResult {
  state: TempoState;
  tool: string;
  reply: string;
  verified: boolean;
  plan: string;
  mode: string;
}

export function blankState(): TempoState;
export function handle(
  state: TempoState,
  command: string,
  options?: { now?: Date; geminiAnswer?: string | null; mode?: string }
): HandleResult;
export function agenda(state: TempoState, startDay: Date, days: number): string;
export const HELP_TEXT: string;
