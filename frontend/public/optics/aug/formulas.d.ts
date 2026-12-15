// SPDX-License-Identifier: AGPL-3.0-only
// Types for the lesson player, which bundles these plain-JS optics formulas.
/* eslint-disable @typescript-eslint/no-explicit-any */
export function num(x: number, digits?: number): string;
export function lensMirrorSteps(sol: any, opts?: { convention?: string; scale?: number; unit?: string }): { values: Record<string, number>; lines: [string, string][]; nature: string[] };
export function refractionSteps(trace: any, e: any, opts?: { scale?: number; unit?: string }): { values: Record<string, number>; lines: [string, string][]; nature: string[] };
export function renderSteps(steps: { lines: [string, string][]; nature?: string[] }): string;
