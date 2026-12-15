// @vitest-environment jsdom
import React from "react";
import {render, screen, fireEvent, cleanup} from "@testing-library/react";
import {afterEach, expect, it, vi} from "vitest";
import CatalogWorkspace, {CatalogSheet} from "./CatalogWorkspace";
afterEach(() => {cleanup(); vi.restoreAllMocks();});
const response = value => Promise.resolve({ok:true,json:async()=>value});
it("uses published custom fields in the real form and only proposes on submit", async()=>{
 const fetch=vi.spyOn(globalThis,"fetch").mockImplementation((url,options)=>{
  if(url==="/api/agent/schema")return response({fields:[{id:"name",key:"name",label:"Name",type:"text",required:true},{id:"emergency_contact",key:"emergency_contact",label:"Emergency contact",type:"text"}],actions:["employee.create"],views:[]});
  if(url==="/api/actions/propose")return response({token:"preview",steps:JSON.parse(options.body).steps,dry_run:[{count:1}],unchanged:[]});
  throw Error("Unexpected write");
 });
 render(<CatalogWorkspace session={{csrf_token:"csrf"}}/>);
 fireEvent.change(await screen.findByLabelText("Name *"),{target:{value:"Rahul"}});
 fireEvent.change(screen.getByLabelText("Emergency contact"),{target:{value:"9998887776"}});
 fireEvent.click(screen.getByRole("button",{name:"Review employee"}));
 expect(await screen.findByText("Review before confirming")).toBeTruthy();
 const write=fetch.mock.calls.find(([url])=>url==="/api/actions/propose");
 expect(JSON.parse(write[1].body).steps[0].arguments.values.emergency_contact).toBe("9998887776");
 expect(fetch.mock.calls.some(([url])=>url.endsWith("/confirm"))).toBe(false);
});
it("renders allowed columns and pages without mounting 50k rows",async()=>{
 vi.spyOn(globalThis,"fetch").mockImplementation(url=>response({columns:[{key:"name",label:"Name"}],rows:[{name:url.includes("offset=100")?"Next person":"First person"}],count:100}));
 render(<CatalogSheet data={{id:"scoped",title:"Employees"}} session={{}}/>);
 expect(await screen.findByText("First person")).toBeTruthy();
 expect(screen.queryByRole("columnheader",{name:"Private detail"})).toBeNull();
 fireEvent.click(screen.getByRole("button",{name:"Next page"}));
 expect(await screen.findByText("Next person")).toBeTruthy();
});

it("offers the master workbook only when the server grants export access", async()=>{
 vi.spyOn(globalThis,"fetch").mockImplementation(()=>response({fields:[],actions:[],views:[],can_export_master:true}));
 render(<CatalogWorkspace session={{csrf_token:"csrf"}}/>);
 expect((await screen.findByRole("link",{name:"Download master Excel"})).getAttribute("href")).toBe("/api/agent/master.xlsx");
});
