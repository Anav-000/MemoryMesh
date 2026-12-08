import { describe, expect, it } from "vitest";
import {
  formatClaimValueForInput,
  isStringIdentifierPredicate,
  parseClaimValueInput,
} from "./claimValueParser";

describe("claimValueParser", () => {
  it("preserves software version identifiers as strings without losing trailing zeros", () => {
    expect(parseClaimValueInput("3.10", "python_version")).toBe("3.10");
    expect(parseClaimValueInput("3.1", "python_version")).toBe("3.1");
    expect(parseClaimValueInput("3", "python_version")).toBe("3");
    expect(parseClaimValueInput("24.04", "os_release")).toBe("24.04");
    expect(parseClaimValueInput("4.20", "sdk_version")).toBe("4.20");
    expect(parseClaimValueInput("2.0", "version")).toBe("2.0");
    expect(parseClaimValueInput("1.00", "runtime_version")).toBe("1.00");
    expect(isStringIdentifierPredicate("python_version")).toBe(true);
    expect(isStringIdentifierPredicate("port")).toBe(false);
    expect(isStringIdentifierPredicate("memory_limit_gb")).toBe(false);
  });

  it("keeps Python 3.10 and Python 3.1 distinct", () => {
    const v310 = parseClaimValueInput("3.10", "python_version");
    const v31 = parseClaimValueInput("3.1", "python_version");
    expect(typeof v310).toBe("string");
    expect(typeof v31).toBe("string");
    expect(v310).not.toBe(v31);
    expect(v310).toBe("3.10");
    expect(v31).toBe("3.1");
  });

  it("preserves legitimate numeric and structured JSON values for other predicates", () => {
    expect(parseClaimValueInput("8080", "port")).toBe(8080);
    expect(parseClaimValueInput("16.5", "memory_limit_gb")).toBe(16.5);
    expect(parseClaimValueInput("-5.5", "temperature_delta")).toBe(-5.5);
    expect(parseClaimValueInput("true", "enabled")).toBe(true);
    expect(parseClaimValueInput("false", "enabled")).toBe(false);
    expect(parseClaimValueInput("null", "optional_field")).toBeNull();
    expect(parseClaimValueInput('{"ssl":"openssl3"}', "runtime_profile")).toEqual({
      ssl: "openssl3",
    });
    expect(parseClaimValueInput('["us-east","eu-west"]', "allowed_region")).toEqual([
      "us-east",
      "eu-west",
    ]);
  });

  it("supports explicit JSON-quoted strings on any predicate and round-trips losslessly", () => {
    expect(parseClaimValueInput('"3.10"', "custom_metric")).toBe("3.10");
    expect(parseClaimValueInput('"8080"', "port")).toBe("8080");
    expect(parseClaimValueInput('"true"', "flag")).toBe("true");

    expect(formatClaimValueForInput("3.10", "python_version")).toBe("3.10");
    expect(
      parseClaimValueInput(
        formatClaimValueForInput("3.10", "python_version"),
        "python_version"
      )
    ).toBe("3.10");

    const quotedFallback = formatClaimValueForInput("3.10", "custom_metric");
    expect(quotedFallback).toBe('"3.10"');
    expect(parseClaimValueInput(quotedFallback, "custom_metric")).toBe("3.10");

    expect(formatClaimValueForInput(8080, "port")).toBe("8080");
    expect(parseClaimValueInput("8080", "port")).toBe(8080);
    expect(formatClaimValueForInput("8080", "port")).toBe('"8080"');
    expect(parseClaimValueInput('"8080"', "port")).toBe("8080");
  });
});
