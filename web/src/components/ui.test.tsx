import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { Brand } from "./ui";

describe("Brand", () => {
  it("uses a bundled logo URL instead of a root-relative public path", () => {
    render(
      <MemoryRouter>
        <Brand />
      </MemoryRouter>,
    );

    const mark = document.querySelector("img.brand-mark");
    expect(mark).toBeInstanceOf(HTMLImageElement);
    expect(mark).toHaveAttribute("src");
    expect(mark?.getAttribute("src")).not.toBe("/logo-mark.png");
    expect(mark?.getAttribute("src")).toMatch(/logo-mark/);
    expect(screen.getByRole("link", { name: "EchoDesk" })).toHaveAttribute("href", "/dashboard");
  });
});
