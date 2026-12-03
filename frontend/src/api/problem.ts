/** RFC 9457 problem document, as the backend sends it (application/problem+json). */
export interface ProblemFieldError {
  field: string;
  message: string;
}

export interface Problem {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  code?: string;
  errors?: ProblemFieldError[];
  request_id?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly fieldErrors: ProblemFieldError[];
  readonly requestId: string | undefined;

  constructor(status: number, problem: Problem | undefined) {
    super(problem?.detail ?? problem?.title ?? `Request failed (${status})`);
    this.name = "ApiError";
    this.status = status;
    this.code = problem?.code;
    this.fieldErrors = problem?.errors ?? [];
    this.requestId = problem?.request_id;
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/** A message that is safe and useful to show a person. */
export function describeError(error: unknown): string {
  if (isApiError(error)) {
    if (error.status === 403) return "You do not have permission to do that.";
    return error.message;
  }
  if (error instanceof TypeError) return "The server could not be reached. Check your connection.";
  return "Something went wrong.";
}
