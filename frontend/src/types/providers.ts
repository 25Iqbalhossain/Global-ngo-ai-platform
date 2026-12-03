export interface ApifyRunResult {
  runId: string;
  actorId: string;
  status: string;
  scrapedPages: number;
  indexedChunks: number;
  sourceName: string;
  errors: string[];
}

export interface ApifyRunRequestPayload {
  urls: string[];
  maxPages?: number;
  sourceName: string;
}
