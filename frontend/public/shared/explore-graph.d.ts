// SPDX-License-Identifier: AGPL-3.0-only
export interface ExploreInput {
  id: string;
  label: string;
  unit: string;
  min: number;
  max: number;
  value: number;
  log?: boolean;
}
export interface ExploreOutput {
  id: string;
  label: string;
  unit: string;
}
export interface ExploreSource {
  inputs(): ExploreInput[];
  outputs(): ExploreOutput[];
  evaluate(inputId: string, x: number): Record<string, number> | undefined;
  seek(inputId: string, x: number): void;
  defaults?(): { input?: string; output?: string };
  pinLabel?(): string;
  format?(value: number, unit: string): string;
  words?: Record<string, string>;
}
export interface ExploreGraph {
  el: HTMLElement;
  refresh(): void;
  select(input?: string, output?: string): void;
  state(): { input: string; output: string; score: number | null };
  destroy(): void;
}
export function mountExploreGraph(host: HTMLElement, source: ExploreSource): ExploreGraph;
export function sampleCurve(
  evaluate: (x: number) => number,
  min: number,
  max: number,
  n?: number,
  log?: boolean,
): { xs: number[]; ys: number[] };
export function robustRange(values: number[], extra?: number[]): [number, number];
export function matchScore(
  sketch: { x: number; y: number }[],
  curve: { xs: number[]; ys: number[] },
  range: [number, number],
): number;
export function breaks(ys: number[], range: [number, number]): Set<number>;
