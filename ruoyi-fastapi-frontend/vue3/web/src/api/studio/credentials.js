import request from '@/utils/request'

const base = '/api/admin/v1'
export const releaseTestCapacity = (id, data, key) => request({
  businessErrorDetails: true, skipErrorMessage: true,
  url: `${base}/credential-tests/${encodeURIComponent(id)}/release-capacity`, method: 'post', data,
  headers: { 'Idempotency-Key': key, repeatSubmit: false },
})
export const getCredentialTestDetails = id => request({ url: `${base}/credential-tests/${encodeURIComponent(id)}/details` })
export const getCredentialTestVideo = id => request({ url: `${base}/credential-tests/${encodeURIComponent(id)}/video`, responseType: 'blob' })
export const getCredentialTestRuntime = () => request({ url: `${base}/credential-test-runtime` })
export const listCredentialTestModels = (id, params, signal) =>
  request({ url: `${base}/credential-versions/${encodeURIComponent(id)}/test-models`, params, signal })
export const listTestCostCenters = (params, signal) => request({ url: `${base}/cost-centers`, params, signal })
export const createCredentialTest = (id, data, key) => request({
  url: `${base}/credential-versions/${encodeURIComponent(id)}/tests`, method: 'post', data,
  headers: { 'Idempotency-Key': key, repeatSubmit: false },
})
export const cancelQueuedTest = id => request({
  url: `${base}/credential-tests/${encodeURIComponent(id)}/cancel-queued`, method: 'post',
})
export const getCredentialTest = (id, signal) =>
  request({ url: `${base}/credential-tests/${encodeURIComponent(id)}`, signal })
export const getCredentialTestPreview = (id, params, imageTest) => imageTest
  ? request({ url: `${base}/credential-versions/${encodeURIComponent(id)}/image-test-preview`, method: 'post',
      params, data: imageTest, headers: { repeatSubmit: false } })
  : request({ url: `${base}/credential-versions/${encodeURIComponent(id)}/test-preview`, params })
export const listCredentialTests = (id, params, signal) =>
  request({ url: `${base}/credential-versions/${encodeURIComponent(id)}/tests`, params, signal })
export const changeCredentialState = (id, action, data, key) =>
  request({
    url: `${base}/credential-versions/${id}/${action}`,
    method: 'post',
    data,
    headers: { 'Idempotency-Key': key, repeatSubmit: false },
  })
export const listCredentials = (params) => request({ url: `${base}/credentials`, params })
export const getCredential = (id) => request({ url: `${base}/credentials/${id}` })
export const listCredentialVersions = (id, params) =>
  request({ url: `${base}/credentials/${id}/versions`, params })
export { listProviderAccounts, getProviderConnection } from './providers'
export const saveCredential = (id, data, key) =>
  request({
    url: id ? `${base}/credentials/${id}/versions` : `${base}/credentials`,
    method: 'post',
    data,
    sensitiveRequest: true,
    headers: { 'Idempotency-Key': key, repeatSubmit: false },
  })
