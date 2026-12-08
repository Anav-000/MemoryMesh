/**
 * Predicate-aware parsing and round-trip formatting for structured claim values.
 *
 * Preserves software version and release identifiers (e.g. "3.10" vs "3.1") as
 * strings without IEEE-754 floating-point trailing-zero loss, while keeping
 * legitimate numeric and structured JSON values intact for other predicates.
 */

const VERSION_IDENTIFIER_PREDICATE_PATTERN =
  /^(?:.*_)?(?:versions?|releases?|semver|tag|revision|build|branch)$/;

const VERSION_SUBJECT_PREDICATES = new Set([
  "python",
  "node",
  "nodejs",
  "java",
  "go",
  "rust",
  "ruby",
  "php",
  "dotnet",
  "cuda",
  "openssl",
  "tls",
  "postgres",
  "postgresql",
  "mysql",
  "ubuntu",
  "debian",
  "alpine",
]);

const JSON_NUMBER_PATTERN = /^-?(?:0|[1-9]\d*)(?:\.\d+)?$/;

export function normalizePredicateName(predicate: string | null | undefined): string {
  if (!predicate) {
    return "";
  }
  return predicate
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, "_")
    .replace(/_+/g, "_")
    .replace(/^_+|_+$/g, "");
}

export function isStringIdentifierPredicate(
  predicate: string | null | undefined
): boolean {
  const normalized = normalizePredicateName(predicate);
  if (!normalized) {
    return false;
  }
  return (
    VERSION_IDENTIFIER_PREDICATE_PATTERN.test(normalized) ||
    VERSION_SUBJECT_PREDICATES.has(normalized)
  );
}

export function parseClaimValueInput(
  raw: string,
  predicate?: string | null
): unknown {
  const trimmed = raw.trim();
  if (!trimmed) {
    return "";
  }

  // Explicit JSON-quoted strings always decode to string without double-quoting.
  if (trimmed.startsWith('"') && trimmed.endsWith('"') && trimmed.length >= 2) {
    try {
      const parsed: unknown = JSON.parse(trimmed);
      if (typeof parsed === "string") {
        return parsed;
      }
    } catch {
      return trimmed;
    }
  }

  // Structured JSON objects, arrays, booleans, and null.
  if (
    trimmed.startsWith("{") ||
    trimmed.startsWith("[") ||
    trimmed === "true" ||
    trimmed === "false" ||
    trimmed === "null"
  ) {
    try {
      return JSON.parse(trimmed);
    } catch {
      return trimmed;
    }
  }

  // Unquoted numeric literals: preserve as string for version/release identifiers
  // so e.g. "3.10" is never coerced to float 3.1 and losing trailing zeros.
  if (JSON_NUMBER_PATTERN.test(trimmed)) {
    if (isStringIdentifierPredicate(predicate)) {
      return trimmed;
    }
    try {
      return JSON.parse(trimmed);
    } catch {
      return trimmed;
    }
  }

  return trimmed;
}

export function formatClaimValueForInput(
  value: unknown,
  predicate?: string | null
): string {
  if (typeof value === "string") {
    // Keep clean unquoted display whenever parseClaimValueInput round-trips identically;
    // otherwise JSON-quote so strings like "3.10" or "8080" on non-version predicates
    // do not silently turn into numbers on submit.
    return parseClaimValueInput(value, predicate) === value
      ? value
      : JSON.stringify(value);
  }
  return JSON.stringify(value);
}
