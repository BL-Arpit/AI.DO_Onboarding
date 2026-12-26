// @vitest-environment jsdom
import React from "react";
import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import FirstRun from "./FirstRun";

const template = readFileSync("../config/first-run.md","utf8");
afterEach(()=>{cleanup();sessionStorage.clear();});
const click = name => fireEvent.click(screen.getByRole("button",{name}));
const edit = (label,value) => fireEvent.change(screen.getByLabelText(label), {target:{value}});

it("preserves step 4 across step 2, refresh and review without requesting inference",()=>{
  const send = vi.fn();
  const check = vi.fn((markdown,request,ready)=>ready({markdown,invites:[]}));
  const wizard = <FirstRun draftKey="test" template={template} check={check} send={send}/>;
  render(wizard);
  edit("Departments","Engineering, HR");
  click(/^4\./);
  edit("Bank document types","CHEQUE");
  click(/^2\./);
  edit("HR admin name","Kim"); edit("HR admin email","kim@example.org");
  click(/^4\./);
  expect(screen.getByLabelText("Bank document types").value).toBe("CHEQUE");
  cleanup();
  render(wizard);
  expect(screen.getByLabelText("Bank document types").value).toBe("CHEQUE");
  click(/^3\./);
  expect(screen.getByText(/Engineering, HR/)).toBeTruthy();
  click("Review");
  expect(check).not.toHaveBeenCalled();
  click("Preview configuration");
  const [text,request] = check.mock.calls[0];
  expect(request).toBe("");
  expect(text).toContain("HR admin: Kim | kim@example.org");
  expect(text).toContain("HR verifier: None");
  expect(text).toContain("Bank document types: CHEQUE");
  fireEvent.click(screen.getByText("Owners and stakeholders")); click("Edit step 2");
  edit("HR admin name","New"); edit("HR admin email","new@example.org");
  click("Review");
  expect(screen.queryByText("Approve and save")).toBeNull();
  expect(send).not.toHaveBeenCalled();
  click("Preview configuration");
  click("Approve and save");
  expect(send.mock.calls[0][0]).toContain("New | new@example.org");
});
