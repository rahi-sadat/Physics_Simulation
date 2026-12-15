// SPDX-License-Identifier: AGPL-3.0-only
// Types for the lesson player, which bundles this plain-JS optics engine.
/* eslint-disable @typescript-eslint/no-explicit-any */
export const IMAGING: Set<string>;
export const REFRACTION: Set<string>;
export const MIRRORS: Set<string>;
export function solveImaging(e: any, bounds: any, opts?: { thirdRay?: boolean; extend?: number }): any;
export function traceRefraction(e: any, bounds: any, maxEvents?: number): any;
export function frame(e: any, objectX?: number): any;
export function axisAt(e: any, x: number): number;
