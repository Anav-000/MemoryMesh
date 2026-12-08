/**
 * Deterministic translation of backend ReconciliationDecision reason codes
 * into clear, human-readable explanations grounded strictly in persisted data.
 */

export interface TranslatedReason {
  code: string;
  label: string;
  explanation: string;
}

const REASON_CODE_MAP: Record<string, { label: string; explanation: string }> = {
  NO_AUTHORITATIVE_CANDIDATE: {
    label: "No Same-Scope Peer",
    explanation:
      "No active, historical, or disputed claim shares the same entity and predicate in this context.",
  },
  CONSERVATIVE_FIRST_ADMISSION: {
    label: "Initial Verified Admission",
    explanation:
      "Incoming claim satisfies admission trust and context rules with zero conflicts.",
  },
  COEXIST_DISTINCT_SCOPE: {
    label: "Distinct Scope Coexistence",
    explanation:
      "Incoming claim belongs to a separate entity or environment context from retrieved candidates.",
  },
  LOW_SOURCE_TRUST: {
    label: "Below Trust Ceiling",
    explanation:
      "Primary source trust weight falls below the minimum safety threshold without independent corroboration.",
  },
  CONSERVATIVE_REJECT: {
    label: "Quarantined Unreliable Claim",
    explanation:
      "Claim moved to quarantined status while preserving original evidence for auditability.",
  },
  INSUFFICIENT_CONTEXT_OR_TRUST: {
    label: "Insufficient Context or Trust",
    explanation:
      "Missing structured context or moderate source trust prevents automatic activation.",
  },
  DIFFERENT_CONTEXT_COEXIST: {
    label: "Separate Context Scope",
    explanation:
      "Contexts conflict on shared keys (e.g., production vs testing), so both truths coexist cleanly.",
  },
  UNKNOWN_CONTEXT_ABSTAIN: {
    label: "Ambiguous Missing Context",
    explanation:
      "Incoming claim omits context while an active contextualized claim exists; abstaining to avoid false overwrite.",
  },
  DISJOINT_VALID_TIME_COEXIST: {
    label: "Non-Overlapping Valid Time",
    explanation:
      "Half-open valid-time intervals do not overlap, allowing past and current states to coexist.",
  },
  HISTORICAL_BACKFILL: {
    label: "Bounded Historical Insertion",
    explanation:
      "Bounded past interval inserted as historical without overwriting current active state.",
  },
  MULTI_VALUED_COEXIST: {
    label: "Multi-Valued Predicate",
    explanation:
      "Predicate cardinality explicitly permits multiple active values simultaneously.",
  },
  SAME_VALUE_EQUIVALENCE: {
    label: "Structural & Semantic Equivalence",
    explanation:
      "Incoming claim asserts the same canonical value without contradiction.",
  },
  MERGE_DUPLICATE_EVIDENCE: {
    label: "Evidence Merged Without Duplication",
    explanation:
      "Corroborating evidence is attached to the authoritative record; same-source duplicates never inflate support.",
  },
  MODIFY_STRUCTURED_OBJECT_ENRICHMENT: {
    label: "Non-Conflicting Attribute Enrichment",
    explanation:
      "JSON object adds new keys without conflicting existing attributes, creating a merged active version.",
  },
  UNKNOWN_PREDICATE_CARDINALITY: {
    label: "Unconfigured Cardinality",
    explanation:
      "Predicate is not classified as single- or multi-valued, triggering conservative human review.",
  },
  MODEL_DISAGREEMENT_ON_EQUAL_VALUE: {
    label: "AI / Structured Disagreement Guard",
    explanation:
      "Pretrained NLI predicted contradiction despite exact equal structured values; abstained safely.",
  },
  ABSTAIN_NEEDS_REVIEW: {
    label: "Conservative Abstention",
    explanation:
      "Assigned needs_review instead of forcing replacement or guessing certainty.",
  },
  LOW_TRUST_CONFLICTING_CLAIM: {
    label: "Weak Source Against Stronger Evidence",
    explanation:
      "Conflicting incoming source trust and evidence strength trail existing authoritative evidence.",
  },
  REJECT_QUARANTINE: {
    label: "Rejected & Quarantined",
    explanation:
      "Quarantined with a directed contradicts edge so retrieval excludes the unreliable claim.",
  },
  VALID_TEMPORAL_TRANSITION: {
    label: "Valid-Time Upgrade Transition",
    explanation:
      "Credible claim begins strictly after an open-ended prior claim, superseding it in real-world valid time.",
  },
  SUFFICIENT_REPLACE_EVIDENCE: {
    label: "Sufficient Provenance for Replacement",
    explanation:
      "Source trust and weighted evidence heuristics exceed replacement thresholds while preserving prior history.",
  },
  CREDIBLE_INCOMPATIBLE_CLAIMS: {
    label: "Credible Incompatible Conflict",
    explanation:
      "Equally credible sources make mutually incompatible claims; surfaced explicitly as disputed.",
  },
  MARK_DISPUTED: {
    label: "Marked Disputed",
    explanation:
      "Both conflicting claims are marked disputed and separated from default authoritative answers.",
  },
};

export function translateReasonCodes(codes: string[]): TranslatedReason[] {
  return codes.map((code) => {
    const entry = REASON_CODE_MAP[code];
    if (entry) {
      return { code, label: entry.label, explanation: entry.explanation };
    }
    return {
      code,
      label: code.replace(/_/g, " "),
      explanation: `Policy rule ${code} applied by reconciliation engine.`,
    };
  });
}
