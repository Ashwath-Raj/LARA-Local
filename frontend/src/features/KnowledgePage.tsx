import React, { useEffect, useState } from 'react';
import { FileText, Search, Upload } from 'lucide-react';
import { api } from '../api/client';
import { KnowledgeSearchEvidence, KnowledgeSource } from '../api/types';
import { Badge, Button, EmptyState, PageHeader, Panel } from '../components/ui';

export function KnowledgePage() {
  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [loading, setLoading] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [classification, setClassification] = useState('INTERNAL');
  const [revision, setRevision] = useState('1.0');
  const [uploading, setUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<KnowledgeSearchEvidence[] | null>(null);

  const loadSources = async () => {
    setLoading(true);
    try {
      const list = await api.getKnowledgeSources();
      setSources(list);
    } catch (err) {
      console.error('Failed to load knowledge sources:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSources();
  }, []);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    setUploadStatus(null);
    setUploadError(null);
    try {
      const res = await api.ingestDocument(file, {
        title: title.trim() || undefined,
        classification,
        revision: revision.trim() || '1.0',
      });
      setUploadStatus(
        `Ingested "${res.source.title}" (${res.source.source_id}) into ${res.chunk_count} searchable chunk(s).`
      );
      setFile(null);
      setTitle('');
      await loadSources();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Document ingestion failed');
    } finally {
      setUploading(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    try {
      const res = await api.searchKnowledge(query.trim(), 8);
      setSearchResults(res.evidence);
    } catch (err) {
      console.error('Knowledge search failed:', err);
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="page">
      <PageHeader
        title="Local Knowledge & Documents"
        subtitle="Upload local PDF, Markdown, TXT, or JSON documents for permission-aware BM25 retrieval."
      />

      <div className="grid-2" style={{ gap: '16px', marginBottom: '16px' }}>
        <Panel title="Upload & Ingest Document" subtitle="Supported: .pdf, .txt, .md, .json (max 20 MB)">
          <form onSubmit={handleUpload} style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <input
              type="file"
              accept=".pdf,.txt,.md,.markdown,.json"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
            <input
              type="text"
              placeholder="Document title (optional)"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              style={{ padding: '8px 10px', borderRadius: '6px', border: '1px solid #cbd5e1' }}
            />
            <div style={{ display: 'flex', gap: '8px' }}>
              <select
                value={classification}
                onChange={(e) => setClassification(e.target.value)}
                style={{ flex: 1, padding: '8px 10px', borderRadius: '6px', border: '1px solid #cbd5e1' }}
              >
                <option value="INTERNAL">INTERNAL</option>
                <option value="PUBLIC">PUBLIC</option>
                <option value="CONFIDENTIAL">CONFIDENTIAL (Supervisor/Admin)</option>
              </select>
              <input
                type="text"
                placeholder="Revision"
                value={revision}
                onChange={(e) => setRevision(e.target.value)}
                style={{ width: '100px', padding: '8px 10px', borderRadius: '6px', border: '1px solid #cbd5e1' }}
              />
            </div>
            <Button type="submit" variant="primary" disabled={!file || uploading}>
              <Upload size={15} />
              {uploading ? 'Extracting & Indexing...' : 'Upload & Ingest'}
            </Button>
            {uploadStatus && (
              <div style={{ fontSize: '0.86rem', color: '#047857' }}>{uploadStatus}</div>
            )}
            {uploadError && (
              <div style={{ fontSize: '0.86rem', color: '#b91c1c' }}>{uploadError}</div>
            )}
          </form>
        </Panel>

        <Panel title="Test Local BM25 Retrieval" subtitle="Search permitted chunks in your tenant">
          <form onSubmit={handleSearch} style={{ display: 'flex', gap: '8px', marginBottom: '12px' }}>
            <input
              type="text"
              placeholder="Search e.g. seal flush vibration threshold..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{ flex: 1, padding: '8px 10px', borderRadius: '6px', border: '1px solid #cbd5e1' }}
            />
            <Button type="submit" variant="secondary" disabled={searching || !query.trim()}>
              <Search size={15} />
              {searching ? 'Searching...' : 'Search'}
            </Button>
          </form>
          {searchResults === null ? (
            <p className="muted" style={{ fontSize: '0.88rem' }}>
              Enter a query to inspect ranked local chunks and provenance.
            </p>
          ) : searchResults.length === 0 ? (
            <EmptyState title="No matching evidence" description="No permitted local chunks matched your query." />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '260px', overflowY: 'auto' }}>
              {searchResults.map((ev) => (
                <div
                  key={ev.evidence_id}
                  style={{ padding: '10px', borderRadius: '8px', border: '1px solid #e2e8f0', background: '#f8fafc' }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem', marginBottom: '4px' }}>
                    <strong>{ev.source_title} ({ev.location || ev.source_id})</strong>
                    <Badge tone="green">score {ev.relevance_score.toFixed(2)}</Badge>
                  </div>
                  <div style={{ fontSize: '0.86rem' }}>{ev.content}</div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <Panel title="Permitted Knowledge Sources" subtitle={`${sources.length} source(s) accessible to your role`}>
        {loading ? (
          <p className="muted">Loading sources...</p>
        ) : sources.length === 0 ? (
          <EmptyState title="No sources indexed" description="Run seed_local.py or upload a local document above." />
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Source ID</th>
                <th>Title</th>
                <th>Revision</th>
                <th>Classification</th>
                <th>Status</th>
                <th>Type</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((s) => (
                <tr key={s.source_id}>
                  <td><code>{s.source_id}</code></td>
                  <td>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                      <FileText size={14} /> {s.title}
                    </span>
                  </td>
                  <td>{s.revision}</td>
                  <td><Badge tone={s.classification === 'CONFIDENTIAL' ? 'amber' : 'neutral'}>{s.classification}</Badge></td>
                  <td><Badge tone={s.status === 'ACTIVE' ? 'green' : 'amber'}>{s.status}</Badge></td>
                  <td>{s.source_type || 'local'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}
