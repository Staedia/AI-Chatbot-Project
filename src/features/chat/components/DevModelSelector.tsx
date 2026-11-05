import { useEffect, useState } from 'react'
import { apiJson } from '../services/apiChatService'
import type { ModelSelection, ProviderName } from '../services/apiChatService'

export function DevModelSelector({
  selection,
  onChange,
}: {
  selection: ModelSelection
  onChange: (selection: ModelSelection) => void
}) {
  const [models, setModels] = useState<string[]>([])
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    setModels([])
    apiJson(`/api/models?provider=${selection.provider}`, { signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted) return
        setModels(data.models)
        if (!data.models.includes(selection.model))
          onChange({ provider: selection.provider, model: data.models[0] ?? '' })
        if (!data.configured) setError('OpenAI API key is missing from the backend configuration.')
        else if (!data.models.length)
          setError('No installed, allowlisted models found. Check backend .env and refresh.')
      })
      .catch((error) => {
        if (!controller.signal.aborted) setError(error.message)
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
    // Model changes do not need another discovery request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selection.provider, revision])
  return (
    <aside
      className="border-b border-stone-200 bg-stone-100 px-6 py-3 text-xs"
      aria-label="Development AI controls"
    >
      <div className="flex flex-wrap items-center gap-3">
        <strong>Development AI</strong>
        <label>
          Provider{' '}
          <select
            aria-label="AI provider"
            value={selection.provider}
            onChange={(e) => onChange({ provider: e.target.value as ProviderName, model: '' })}
            className="rounded border bg-white p-2"
          >
            <option value="ollama">Ollama</option>
            <option value="openai">OpenAI</option>
          </select>
        </label>
        <label>
          Model{' '}
          <select
            aria-label="AI model"
            value={selection.model}
            disabled={loading || !models.length}
            onChange={(e) => onChange({ ...selection, model: e.target.value })}
            className="rounded border bg-white p-2"
          >
            <option value="">{loading ? 'Loading…' : 'Select a model'}</option>
            {models.map((model) => (
              <option key={model}>{model}</option>
            ))}
          </select>
        </label>
        <button
          className="rounded border bg-white p-2"
          onClick={() => setRevision((v) => v + 1)}
          disabled={loading}
        >
          Refresh models
        </button>
        <span>Each model keeps its own conversation this session.</span>
      </div>
      {error && (
        <p className="mt-2 text-red-800" role="status">
          {error}
        </p>
      )}
    </aside>
  )
}
