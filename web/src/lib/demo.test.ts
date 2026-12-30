import { describe, expect, it } from "vitest";
import { demoCalls } from "./demo";

describe("demoCalls", () => {
  it("uses a bundled recording URL instead of a root-relative public path", () => {
    const urls = demoCalls().map((call) => call.recordingUrl);
    expect(urls.length).toBeGreaterThan(0);
    for (const url of urls) {
      expect(url).toBeTruthy();
      expect(url).not.toBe("/demo-recording.wav");
      expect(url).toMatch(/demo-recording/);
    }
  });
});
