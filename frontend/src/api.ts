// Client for the part generator (../backend). Refusals come back as a
// sentence meant for the person, so errors carry that sentence unchanged.

export type ParamSpec = {
  key: string;
  label: string;
  unit: string;
  default: number | string;
} & (
  | { type: "number" | "integer"; min: number | null; max: number | null }
  | { type: "choice"; options: string[] }
);

export type PartSpec = {
  id: string;
  label: string;
  category: string;
  standard: string;
  params: ParamSpec[];
};

export type Figure = { label: string; value: number; unit: string };
export type Values = Record<string, number | string>;
export type Format = "step" | "stl";

const CONNECTION = "The part generator is not answering. Check that the backend is running, then try again.";

async function call(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error(CONNECTION);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error ?? CONNECTION);
  }
  return response;
}

const post = (values: Values, signal?: AbortSignal): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(values),
  signal,
});

export async function fetchParts(): Promise<PartSpec[]> {
  return (await (await call("/v1/parts")).json()).parts;
}

export async function validate(id: string, values: Values, signal?: AbortSignal): Promise<Figure[]> {
  return (await (await call(`/v1/parts/${id}/validate`, post(values, signal))).json()).figures;
}

export async function fetchModel(id: string, format: Format, values: Values): Promise<Blob> {
  return (await call(`/v1/parts/${id}/model/${format}`, post(values))).blob();
}
