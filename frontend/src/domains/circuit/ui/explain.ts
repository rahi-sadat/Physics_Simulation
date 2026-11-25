import type { AppState } from "./state";
import { $ } from "../../../shell/dom";
import { explanations } from "../solver/explain";
import { circuitWorked } from "../formulas";
import { renderWorkedMath, plainNumber } from "../../../shared/worked-math";
import { t, digits } from "../../../shell/language";
import "../../../shared/worked-math.css";
export function renderExplanation(appState: AppState) {
  const worked = $("circuit-worked");
  if (worked)
    renderWorkedMath(
      worked,
      appState.net && appState.solution
        ? circuitWorked(appState.net, appState.solution, {
            time: appState.time,
            mode: appState.mode,
            selected: appState.selected,
            number: (value, places) => digits(plainNumber(value, places)),
          })
        : null,
      t,
    );
  const list = $("explanations");
  if (
    !appState.net ||
    !appState.solution ||
    !list ||
    list.closest<HTMLElement>("[role=tabpanel]")?.hidden
  )
    return;
  list.replaceChildren(
    ...explanations(appState.net, appState.solution, appState.time).map(
      (text) => {
        const item = document.createElement("li");
        item.textContent = text;
        return item;
      },
    ),
  );
}
