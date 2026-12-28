// 見る地域の局の、画面で共有する状態。読めない時も局の番号が出るよう、最後に読めたものをこの端末に残す。

import { apiGet, apiPut } from './api';
import { NO_STATIONS, normalizeStations, type StationInfo } from './stations';

const KEY = 'triptych.stations';

function saved(): StationInfo {
  try {
    return normalizeStations(JSON.parse(localStorage.getItem(KEY) ?? 'null'));
  } catch {
    return NO_STATIONS;
  }
}

export const stationState = $state<{ info: StationInfo }>({ info: saved() });

function show(raw: unknown) {
  const info = normalizeStations(raw);
  if (!info.area) return;
  stationState.info = info;
  try {
    localStorage.setItem(KEY, JSON.stringify(info));
  } catch {
    // 残せなくても、開いている間は使える
  }
}

export async function loadStations(): Promise<void> {
  try {
    show(await apiGet<unknown>('/api/stations'));
  } catch {
    // 古い collector・つながらない時は、残してあるもので出す
  }
}

/** 見る地域を変える。collector に残るので、次に開いた時も、ほかの端末でも同じ。 */
export async function saveArea(area: string): Promise<void> {
  show(await apiPut<unknown>('/api/stations', { area }));
}
