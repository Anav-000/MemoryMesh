/**
 * Bounded deterministic domain parser for assisted claim entry.
 * Explicitly NOT an LLM or general-purpose NLP extractor: never invents
 * missing context, dates, or provenance sources.
 */

export interface AssistedClaimDraft {
  entityName: string | null;
  entityType: string | null;
  predicate: string | null;
  value: string | null;
  context: Record<string, unknown> | null;
  validFromIso: string | null;
  validToIso: string | null;
  matchedFields: string[];
  warnings: string[];
  disclaimer: string;
}

const MONTH_MAP: Record<string, string> = {
  jan: "01",
  january: "01",
  feb: "02",
  february: "02",
  mar: "03",
  march: "03",
  apr: "04",
  april: "04",
  may: "05",
  jun: "06",
  june: "06",
  jul: "07",
  july: "07",
  aug: "08",
  august: "08",
  sep: "09",
  september: "09",
  oct: "10",
  october: "10",
  nov: "11",
  november: "11",
  dec: "12",
  december: "12",
};

export function parseDomainClaimSentence(rawText: string): AssistedClaimDraft {
  const text = rawText.trim();
  const matchedFields: string[] = [];
  const warnings: string[] = [];

  let entityName: string | null = null;
  let entityType: string | null = null;
  let predicate: string | null = null;
  let value: string | null = null;
  let context: Record<string, unknown> | null = null;
  let validFromIso: string | null = null;
  let validToIso: string | null = null;

  if (!text) {
    return {
      entityName,
      entityType,
      predicate,
      value,
      context,
      validFromIso,
      validToIso,
      matchedFields,
      warnings: ["Enter a sentence describing an entity, attribute, or version update."],
      disclaimer:
        "Assisted deterministic extraction (pattern-based, not an LLM). Inspect and verify every field before ingestion.",
    };
  }

  // 1. Entity extraction: Server X / Host X / ArenaHost-xxx / Service / Policy
  const entityMatch = text.match(
    /\b(Server\s+[A-Za-z0-9_-]+|ArenaHost-[A-Za-z0-9]+|ArenaPolicy-[A-Za-z0-9]+|ArenaCompat-[A-Za-z0-9]+|ArenaRelease-[A-Za-z0-9]+|Database\s+[A-Za-z0-9_-]+|Service\s+[A-Za-z0-9_-]+)\b/i
  );
  if (entityMatch) {
    entityName = entityMatch[1].replace(/\s+/g, " ").trim();
    entityType = /policy/i.test(entityName)
      ? "policy"
      : /database/i.test(entityName)
        ? "database"
        : /service/i.test(entityName)
          ? "service"
          : "server";
    matchedFields.push("entity_name");
  } else {
    warnings.push("Could not identify a known infrastructure entity; enter Entity Name manually.");
  }

  // 2. Supported predicates & values
  const pyMatch = text.match(/\bPython\s+([0-9]+\.[0-9]+(?:\.[0-9]+)?)\b/i);
  const regionMatch = text.match(
    /\b(?:primary\s+)?region\s+(?:is\s+)?([a-z]{2}-[a-z]+(?:-\d+)?)\b/i
  );
  const osMatch = text.match(/\b(Ubuntu\s+[0-9]+\.[0-9]+|Debian\s+[0-9]+|Alpine\s+[0-9]+\.[0-9]+)\b/i);
  const sslMatch = text.match(/\b(openssl[0-9.]*)\b/i);

  if (pyMatch) {
    predicate = "python_version";
    value = pyMatch[1];
    matchedFields.push("predicate", "value");
  } else if (regionMatch) {
    predicate = "primary_region";
    value = regionMatch[1].toLowerCase();
    matchedFields.push("predicate", "value");
  } else if (osMatch) {
    predicate = "os_release";
    value = osMatch[1];
    matchedFields.push("predicate", "value");
  } else if (sslMatch) {
    predicate = "runtime_profile";
    value = JSON.stringify({ ssl: sslMatch[1].toLowerCase() });
    matchedFields.push("predicate", "value");
  } else {
    warnings.push(
      "Sentence did not match supported predicates (python_version, primary_region, os_release, runtime_profile); complete Predicate & Value manually."
    );
  }

  // 3. Explicit environment context (never invented when omitted)
  const ctxMatch = text.match(
    /\b(?:in|for|on)\s+(production|staging|testing|development)\b/i
  );
  if (ctxMatch) {
    context = { environment: ctxMatch[1].toLowerCase() };
    matchedFields.push("context");
  } else {
    warnings.push("No explicit environment (production/testing/staging) found; context left empty.");
  }

  // 4. Explicit valid-time dates (ISO range or YYYY-MM-DD or Month DD)
  const rangeMatch = text.match(
    /\bfrom\s+(\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})\b/i
  );
  const isoMatch = text.match(/\b(\d{4}-\d{2}-\d{2})\b/);
  const namedDateMatch = text.match(
    /\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?\b/i
  );

  if (rangeMatch) {
    validFromIso = `${rangeMatch[1]}T00:00:00Z`;
    validToIso = `${rangeMatch[2]}T00:00:00Z`;
    matchedFields.push("valid_from", "valid_to");
  } else if (isoMatch) {
    validFromIso = `${isoMatch[1]}T00:00:00Z`;
    matchedFields.push("valid_from");
  } else if (namedDateMatch) {
    const mon = MONTH_MAP[namedDateMatch[1].toLowerCase()];
    const day = namedDateMatch[2].padStart(2, "0");
    if (namedDateMatch[3]) {
      validFromIso = `${namedDateMatch[3]}-${mon}-${day}T00:00:00Z`;
      matchedFields.push("valid_from");
    } else {
      warnings.push(
        `Detected "${namedDateMatch[1]} ${namedDateMatch[2]}" without a year; specify full ISO UTC valid_from manually rather than guessing a year.`
      );
    }
  } else {
    warnings.push("No explicit effective date found; valid_from left blank for manual entry or current time.");
  }

  return {
    entityName,
    entityType,
    predicate,
    value,
    context,
    validFromIso,
    validToIso,
    matchedFields,
    warnings,
    disclaimer:
      "Assisted deterministic extraction (pattern-based, not an LLM). Inspect and verify every field before ingestion.",
  };
}
