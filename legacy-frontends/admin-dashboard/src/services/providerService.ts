import { httpClient } from "./httpClient";
import type {
  ApifyRunRequestPayload,
  ApifyRunResult,
} from "../types/providers";

type ApifyRunApiResponse = {
  run_id: string;
  actor_id: string;
  status: string;
  scraped_pages: number;
  indexed_chunks: number;
  source_name: string;
  errors?: string[];
};

const mapApifyRun = (payload: ApifyRunApiResponse): ApifyRunResult => ({
  runId: payload.run_id,
  actorId: payload.actor_id,
  status: payload.status,
  scrapedPages: payload.scraped_pages,
  indexedChunks: payload.indexed_chunks,
  sourceName: payload.source_name,
  errors: Array.isArray(payload.errors) ? payload.errors : [],
});

export const runApifyIngestion = async (
  payload: ApifyRunRequestPayload,
): Promise<ApifyRunResult> => {
  const response = await httpClient.post<ApifyRunApiResponse>("/scraping/apify/run", {
    urls: payload.urls,
    max_pages: payload.maxPages,
    source_name: payload.sourceName,
  });

  return mapApifyRun(response.data);
};

export const fetchApifyRunStatus = async (runId: string): Promise<ApifyRunResult> => {
  const response = await httpClient.get<ApifyRunApiResponse>(`/scraping/apify/status/${runId}`);
  return mapApifyRun(response.data);
};
