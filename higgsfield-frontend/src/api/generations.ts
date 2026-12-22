import { request, requestBlob, requestEventStream } from './client'
import { parseEventStream, type ServerEvent } from '@/utils/eventStream'
import type { DraftBody, DraftReference } from './creation'

export const retryGenerationArchive = (
  id: string,
  data: { revision: string; outputIds: string[] },
  key: string,
  signal?: AbortSignal,
) =>
  request<{
    code: number
    data: { jobId: string; revision: string; accepted: boolean; outputIds: string[] }
  }>({
    url: `/api/v1/generations/${encodeURIComponent(id)}/retry-archive`,
      signal,
    method: 'post',
    data,
    headers: { 'Idempotency-Key': key },
  })

export interface GenerationSubmission {
  confirmedUnknownJobId?: string
  videoStage?: 'sample' | 'final'
  projectId: string
  kind: 'image' | 'video'
  modelVersionId: string
  prompt: DraftBody['prompt']
  parameters: DraftBody['parameters']
  references: DraftReference[]
  folderId?: string | null
  sourceJobId?: string | null
  draftId?: string
  draftRevision?: string
  targetElementId?: string
  estimateToken?: string
}
export type VideoReferenceInput = Pick<GenerationSubmission, 'projectId' | 'modelVersionId' | 'references'> & { taskType?: 'edit' | 'extend'; extendDirection?: 'before' | 'after' }
export interface PreparedReference {
  ordinal: number
  compiledOrdinal: number
  assetVersionId: string
  state: 'ready' | 'pending' | 'unregistered' | 'registering' | 'processing' | 'failed' | 'expired' | 'unknown'
  url?: string
  validUntil?: string
  reason?: string
}
export const referenceStatus = (data: VideoReferenceInput, signal: AbortSignal, includeUrls: boolean) =>
  request<{ code: number; data: { required: boolean; rows: PreparedReference[] } }>({
    url: '/api/v1/generations/reference-status', method: 'post', params: { include_urls: includeUrls },
    data, signal, timeout: 90000,
  })
export const prepareReferences = (data: VideoReferenceInput, signal: AbortSignal, renew = false) =>
  request<{ code: number }>({
    url: '/api/v1/generations/prepare-references', method: 'post', params: { renew }, data, signal, timeout: 300000,
  })
export const checkVideoReferences = (data: VideoReferenceInput, signal: AbortSignal) =>
  request<{ code: number; data: { issues: string[]; adapted: string[]; videoSeconds?: string; videoDurations?: Record<string, string> } }>({
    url: '/api/v1/generations/check-video-references', method: 'post', data, signal, timeout: 120000,
  })

export interface GenerationValidation {
  unresolvedJobId?: string
  valid: boolean
  issues: { field: string; code: string; message: string }[]
  normalizedParameters: Record<string, unknown>
  estimateVisibility: 'visible' | 'hidden'
  estimate?: { amount: string; currency: string }
  estimateToken?: string
  expiresAt?: string
}
export interface GenerationAccepted {
  id: string
  resourceType: 'generation'
  status: 'accepted'
  revision: string
}
export const validateGeneration = (data: GenerationSubmission, signal: AbortSignal) =>
  request<{ code: number; data: GenerationValidation }>({
    url: '/api/v1/generations/validate',
    method: 'post',
    data,
    signal,
  })
export const submitGeneration = (data: GenerationSubmission, key: string) =>
  request<{ code: number; data: GenerationAccepted }>({
    url: '/api/v1/generations',
    method: 'post',
    timeout: data.references.length ? 90000 : 15000,
    data,
    headers: { 'Idempotency-Key': key },
  })

export async function subscribeGeneration(
  id: string,
  cursor: string | undefined,
  signal: AbortSignal,
  receive: (event: ServerEvent) => Promise<void>,
  opened: () => void = () => {},
) {
  const body = await requestEventStream(`/api/v1/generations/${id}/events`, cursor, signal)
  opened()
  for await (const event of parseEventStream(body)) {
    if (signal.aborted) return
    await receive(event)
  }
}

export async function subscribeProjectActivity(projectId: string, signal: AbortSignal, receive: (event: ServerEvent) => Promise<void>) {
  const body = await requestEventStream(`/api/v1/projects/${projectId}/generation-events`, undefined, signal)
  for await (const event of parseEventStream(body)) {
    if (signal.aborted) return
    await receive(event)
  }
}

export interface GenerationOutput {
  archiveFailure?: 'unsupported_format' | 'invalid_metadata' | null
  archivePaused?: boolean
  archiveNextRetryAt?: string | null
  destinationIssue?: string | null
  id: string
  jobId: string
  ordinal: number
  kind: 'image' | 'video' | 'text'
  workStatus: 'none' | 'working' | 'review' | 'approved' | 'rejected'
  actualMetadata: {
    width?: number
    height?: number
    durationSeconds?: string
    format?: string
    revisedPrompt?: string
  }
  sourceUrl?: string
  downloadRequests?: { startedAt: string; range?: string; conditional: boolean; httpStatus?: number; error?: string }[]
  archiveProgress?: { errorCode?: string; requests?: number; stage?: 'downloading' | 'verifying' | 'complete' | 'failed'; bytes?: number; totalBytes?: number | null; elapsedSeconds?: number
    bytesPerSecond?: number; networkSeconds?: number; writeSeconds?: number; verifySeconds?: number
  }
  archiveState:
    | 'not_started'
    | 'archiving'
    | 'archived'
    | 'archive_failed'
    | 'source_expired'
    | 'not_applicable'
  revision: string
  text?: string
  file?: { id: string; state: 'ready' | 'unavailable'; mimeType: string; byteSize: string }
  previewUrl?: string
  downloadUrl?: string
  allowedActions: string[]
}
export const updateOutputStatus = (
  id: string,
  data: { revision: string; workStatus: GenerationOutput['workStatus']; reason: string },
  key: string,
  signal?: AbortSignal,
) => request<{ code: number; data: GenerationOutput }>({
  url: `/api/v1/outputs/${encodeURIComponent(id)}/work-status`, method: 'post', data, signal,
  headers: { 'Idempotency-Key': key },
})
export type SampleFinalFormat = 'mp4' | 'mov'
export interface SampleFinalSource {
  sampleEstimate?: {
    ratio: string | null
    duration: number | null
    references: { role: string; seconds?: string | number | null }[]
  } | null
  id: string
  projectId: string
  model: { versionId: string }
  sampleExpiresAt?: string | null
  sampleFinals?: {
    id: string
    resolution: string
    outputFormat?: SampleFinalFormat
    failed: boolean
    inProgress?: boolean
    assetVersionId?: string | null
  }[]
}
export interface GenerationSnapshot extends GenerationSummary {
  sampleEstimate?: SampleFinalSource['sampleEstimate']
  sampleExpiresAt?: SampleFinalSource['sampleExpiresAt']
  sampleFinals?: SampleFinalSource['sampleFinals']
  execution?: {
    pollSummary?: { firstQueryAt?: string | null; resultAt?: string | null; resultWaitMs?: number | null; count: number; finishedCount: number; requestMs: number | null }
    references?: { portrait?: boolean; assetVersionId?: string; ordinal: number; mediaType: string;
      rejection?: { name: string | null; reason: string; copyright: boolean }; transfers: {
      mode: 'upload' | 'inline' | 'reuse'; bytes: number | null; durationMs: number | null
    }[] }[]
    supplierWaits?: { operation: string; sent: boolean; finished: boolean; videoResultMs?: number | null; headersMs: number | null; bodyMs: number | null; elapsedMs: number | null }[]
    attemptCount: number
    events: { id: string; time: string; label: string; code?: string; outputId?: string; archiveState?: string; sincePreviousMs?: number | null }[]
    calls: {
      preparation?: boolean; beforeSubmit?: boolean; ordinals?: number[]
      assetStatus?: string; urlExpired?: boolean
      groupAction?: 'resolve' | 'reconcile'; outcome?: string; expiresAt?: string; issue?: string
      file?: { byteSize?: string; mimeType?: string; sha256?: string }
      id: string; operation: string; httpStatus: number | null; acceptance: string
      startedAt: string | null; finishedAt: string | null
      exchanges: {
        startedAt: string | null; finishedAt: string | null; httpStatus: number | null
        method?: string; endpoint?: string; headers?: Record<string,string>
        uploadIssue?: string | null; uploadReason?: string | null; uploadEndpoint?: string | null; gatewaySessionId?: string | null
        requestSentAt?: string | null; responseHeadersAt?: string | null; responseBodyAt?: string | null
        timingsMs?: Record<string, number>
        requestBodyBytes?: number | null
        requestBodySha256?: string | null
        curl?: string | null
        transport: string | null; request: unknown; response: unknown; issue: unknown
        diagnostic?: { exceptionType?: string; receivedBytes?: number; phase?: string; failedPhase?: string; [key: string]: unknown }
      }[]
    }[]
  }
  sourceJobId?: string | null
  elementDestination?: { id: string; projectId: string; name: string } | null
  cancelState: 'none' | 'requested' | 'confirmed' | 'rejected' | 'unsupported'
  updateTime: string
  model: { id: string; versionId: string; displayName: string }
  outputs: GenerationOutput[]
  outputsVisibility: 'visible' | 'hidden'
  usageState: 'unknown' | 'partial' | 'available'
  billingVisibility: 'unavailable' | 'hidden' | 'visible'
  billing?: {
    platform: { amount: string | null; currency: string; state: GenerationSummary['billingState'] }
    resolution: string | null
    requestedSeconds: number | null
    hasReferenceVideo: boolean | null
    totalTokens: string | null
    adjustment: string
    lines: {
      id: string
      itemCode: string
      quantity: string
      unitQuantity: string
      unitPrice: string
      amount: string
      formulaTemplate?: 'linear' | 'tiered'
      quantityFrom?: string
      quantityTo?: string | null
    }[]
    usage: {
      subjects: {
        subjectId: string
        inputTokens: string | null
        outputTokens: string | null
        videoTokens: string | null
        imageCount: number | null
        inputSeconds?: string | null
        generatedSeconds?: string | null
        /** 既有计费时长字段，H3 为供应商返回的总秒数。 */
        outputSeconds: string | null
        referenceSeconds: string | null
      }[]
    }
  }
  eventCursor: string
}
export function cancelGeneration(
  id: string,
  data: { revision: string; reason: string },
  key: string,
  signal?: AbortSignal,
) {
  return request<{ code: number; data: { task: GenerationSnapshot } }>({
    url: `/api/v1/generations/${id}/cancel`,
      signal,
    method: 'post',
    data,
    headers: { 'Idempotency-Key': key },
  })
}
export interface GenerationInput {
  prompt: DraftBody['prompt']
  parameters: Record<string, unknown>
  references: DraftReference[]
  modelVersionId: string
  createTime: string
}
export const getGeneration = (id: string, signal: AbortSignal) =>
  request<{ code: number; data: GenerationSnapshot }>({ url: `/api/v1/generations/${id}`, signal })
export const getGenerationInput = (id: string, signal: AbortSignal) =>
  request<{ code: number; data: GenerationInput }>({
    url: `/api/v1/generations/${id}/input`,
    signal,
  })
export const getOutputMedia = (id: string, download: boolean, signal: AbortSignal) =>
  requestBlob({ url: `/api/v1/outputs/${id}/${download ? 'download' : 'preview'}`, signal })
export const getOutputThumbnail = (id: string, signal: AbortSignal) =>
  requestBlob({ url: `/api/v1/outputs/${id}/thumbnail`, signal })
export const getOutput = (id: string, signal: AbortSignal) =>
  request<{ code: number; data: GenerationOutput }>({ url: `/api/v1/outputs/${id}`, signal })

export type GenerationState =
  | 'accepted'
  | 'preparing'
  | 'submitting'
  | 'submission_unknown'
  | 'running'
  | 'finished'
  | 'blocked'
export type GenerationKind = 'image' | 'video' | 'chat'
export interface GenerationSummary {
  diagnostic?: { code: string; phase: 'prepare' | 'submit' | 'poll'; message: string } | null
  creatorName?: string
  videoStage?: 'sample' | 'final' | null
  queueReason?: 'capacity_unknown' | 'capacity_full' | 'channel_paused' | null
  folderId?: string | null
  executionStage?: string | null
  executionIssue?: { code: string; title: string; message: string }
  submissionIssue?: { code: string; title: string; message: string }
  requestState?: 'not_started' | 'preparing_request' | 'awaiting_response' | 'response_received' | 'transport_error' | 'gateway_timeout'
    | 'input_image_privacy_rejected' | 'input_video_privacy_rejected'
  promptExcerpt?: string
  id: string
  projectId: string
  projectName?: string
  cardPreview?: { outputId: string; revision: string; kind: 'image' | 'video' }
  billingVisibility?: 'visible' | 'hidden' | 'unavailable'
  billingSummary?: { amount: string | null; currency: string; state: 'pending' | 'calculated' | 'confirmed' | 'disputed' }
  kind: GenerationKind
  createTime: string
  revision: string
  orchestrationState: GenerationState
  upstreamState:
    'not_submitted' | 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled' | 'unknown'
  archiveSummary: { total: number; ready: number; failed: number; pending: number }
  billingState: 'pending' | 'calculated' | 'confirmed' | 'disputed'
  allowedActions: string[]
}
export interface GenerationQuery {
  creatorId?: string
  category?: 'active' | 'attention' | 'done'
  scope: 'mine' | 'project'
  projectId?: string
  folderId?: string
  rootFolder?: boolean
  kind?: GenerationKind
  state?: GenerationState
  from?: string
  to?: string
  pageNum: number
  pageSize: number
}
export function listGenerations(params: GenerationQuery, signal?: AbortSignal) {
  return request<{ code: number; rows: GenerationSummary[]; creators?: Record<string, string>; total: number; hasNext: boolean }>({
    url: '/api/v1/generations',
    params,
    signal,
  })
}

export interface GenerationActivity {
  projectActiveCount: number
  rows: GenerationSummary[]
  hasNext: boolean
}
export function getGenerationActivity(params: { projectId: string; pageNum: number; trackedIds: string }, signal: AbortSignal) {
  return request<{ code: number; data: GenerationActivity }>({ url: '/api/v1/generations/activity', params, signal })
}
