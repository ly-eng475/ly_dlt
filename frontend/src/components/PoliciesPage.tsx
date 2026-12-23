import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  FileUp,
  Lock,
  Search,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import {
  deletePolicy,
  fetchPolicies,
  searchPolicies,
  updatePolicy,
  uploadPolicyFile,
} from '../api/client';
import type { PolicyDocument, PolicySearchResponse, UserInfo } from '../types/domain';

interface PoliciesPageProps {
  currentUser: UserInfo | null;
}

const SAMPLE_QUERIES = [
  '高新技术企业入驻研发办公有什么租金补贴政策？',
  '2024 过渡期 50% 租金减免',
  '内部招商底价授权矩阵 92折',
  '火星殖民地宇宙飞船燃料采购补贴',
];

export function PoliciesPage({ currentUser }: PoliciesPageProps) {
  const [policies, setPolicies] = useState<PolicyDocument[]>([]);
  const [query, setQuery] = useState('高新技术企业入驻研发办公有什么租金补贴政策？');
  const [docTypeFilter, setDocTypeFilter] = useState('');
  const [searchResult, setSearchResult] = useState<PolicySearchResponse | null>(null);
  const [searching, setSearching] = useState(false);

  // 上传文档表单状态
  const [showUpload, setShowUpload] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [policyCode, setPolicyCode] = useState('');
  const [title, setTitle] = useState('');
  const [docType, setDocType] = useState('产业扶持政策');
  const [visibility, setVisibility] = useState('public');
  const [uploading, setUploading] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const isTenant = currentUser?.role === 'tenant_user';

  async function loadPolicies() {
    try {
      const list = await fetchPolicies();
      setPolicies(list);
    } catch {
      // 忽略异常
    }
  }

  useEffect(() => {
    void loadPolicies();
  }, [currentUser?.username]);

  async function handleSearch(qOverride?: string) {
    const q = (qOverride ?? query).trim();
    if (!q) return;
    setSearching(true);
    setFeedback(null);
    try {
      const res = await searchPolicies({
        query: q,
        doc_type: docTypeFilter || undefined,
        top_k: 4,
      });
      setSearchResult(res);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : '检索失败');
    } finally {
      setSearching(false);
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !policyCode.trim() || !title.trim()) return;
    setUploading(true);
    setFeedback(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('policy_code', policyCode.trim());
      fd.append('title', title.trim());
      fd.append('doc_type', docType);
      fd.append('visibility', visibility);
      await uploadPolicyFile(fd);
      setPolicyCode('');
      setTitle('');
      setFile(null);
      setShowUpload(false);
      setFeedback('文档已完成父子分块并同步写入 Milvus 双路混合索引。');
      await loadPolicies();
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : '文档上传失败');
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* Milvus 双路混合检索区 */}
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              Policy RAG 在线混合检索（Milvus Dense + Sparse WeightedRanker + BGE-Reranker）
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              自动过滤过期废止政策、按 RBAC 角色隔离内部资料，低置信度命中触发证据质检明确拒答并附原文出处。
            </p>
          </div>
          {!isTenant && (
            <button
              type="button"
              onClick={() => setShowUpload((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
            >
              <FileUp className="h-3.5 w-3.5" />
              上传政策 / SOP 文档
            </button>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSearch();
          }}
          className="mt-3 flex flex-wrap gap-2"
        >
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入政策咨询问题、补贴条件、物业维保范围或应急规范…"
            className="min-w-[260px] flex-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs focus:border-indigo-500 focus:bg-white focus:outline-none"
          />
          <select
            value={docTypeFilter}
            onChange={(e) => setDocTypeFilter(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-700"
          >
            <option value="">全部文档类型</option>
            <option value="产业扶持政策">产业扶持政策</option>
            <option value="招商与入驻规则">招商与入驻规则</option>
            <option value="企业服务与物业维保规范">企业服务与物业维保规范</option>
            <option value="物业与安全应急指南">物业与安全应急指南</option>
          </select>
          <button
            type="submit"
            disabled={searching}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <Search className="h-3.5 w-3.5" />
            {searching ? '检索精排中…' : '混合检索'}
          </button>
        </form>

        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-slate-400">典型验证问句：</span>
          {SAMPLE_QUERIES.map((sq) => (
            <button
              key={sq}
              type="button"
              onClick={() => {
                setQuery(sq);
                void handleSearch(sq);
              }}
              className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] text-slate-600 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
            >
              {sq}
            </button>
          ))}
        </div>

        {feedback && (
          <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
            {feedback}
          </div>
        )}

        {/* 上传表单抽屉 */}
        {showUpload && !isTenant && (
          <form
            onSubmit={(e) => void handleUpload(e)}
            className="mt-3 grid grid-cols-1 gap-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-3.5 md:grid-cols-5"
          >
            <input
              value={policyCode}
              onChange={(e) => setPolicyCode(e.target.value)}
              placeholder="文档编号（如 POL-2026-08）"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              required
            />
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="文档标题"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              required
            />
            <select
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            >
              <option value="产业扶持政策">产业扶持政策</option>
              <option value="招商与入驻规则">招商与入驻规则</option>
              <option value="企业服务与物业维保规范">企业服务与物业维保规范</option>
              <option value="物业与安全应急指南">物业与安全应急指南</option>
            </select>
            <select
              value={visibility}
              onChange={(e) => setVisibility(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            >
              <option value="public">公开可见（含租户）</option>
              <option value="internal">仅园区内部可见</option>
            </select>
            <div className="flex items-center gap-2">
              <input
                type="file"
                accept=".md,.txt,.pdf,.docx"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="w-full text-[11px]"
                required
              />
              <button
                type="submit"
                disabled={uploading}
                className="shrink-0 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
              >
                {uploading ? '入库中' : '入库'}
              </button>
            </div>
          </form>
        )}

        {/* 检索结果区 */}
        {searchResult && (
          <div className="mt-4 space-y-2.5 border-t border-slate-100 pt-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
              <span>
                查询改写：<code className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">{searchResult.rewritten_query}</code>
              </span>
              <span>
                最高精排分：<strong className="font-mono text-slate-900">{searchResult.top_score.toFixed(4)}</strong>（质检门槛 {searchResult.confidence_threshold}）
              </span>
            </div>

            {!searchResult.evidence_sufficient ? (
              <div className="flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <div className="font-semibold">证据质检拦截 · 已触发安全拒答兜底</div>
                  <p className="mt-1 leading-relaxed">{searchResult.fallback_notice}</p>
                </div>
              </div>
            ) : (
              <div className="space-y-2.5">
                {searchResult.hits.map((hit, idx) => (
                  <div
                    key={`${hit.policy_code}-${idx}`}
                    className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="font-semibold text-indigo-900">{hit.citation}</div>
                      <div className="flex items-center gap-1.5">
                        <span className="rounded bg-emerald-100 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-800">
                          精排 {hit.rerank_score.toFixed(3)}
                        </span>
                        <span className="rounded bg-slate-200 px-2 py-0.5 font-mono text-[10px] text-slate-700">
                          双路 {hit.hybrid_score.toFixed(3)}
                        </span>
                      </div>
                    </div>
                    <p className="mt-2 whitespace-pre-wrap leading-relaxed text-slate-700">
                      {hit.parent_content}
                    </p>
                    <div className="mt-2 text-[11px] text-slate-400">
                      类型：{hit.doc_type} · 有效期：{hit.effective_date} 至 {hit.expiry_date} · 可见性：
                      {hit.visibility === 'internal' ? '仅园区内部' : '公开'}
                    </div>
                  </div>
                ))}
                {searchResult.disclaimer && (
                  <div className="text-[11px] text-slate-500">※ {searchResult.disclaimer}</div>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      {/* 知识库文档全量台账 */}
      <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
            <BookOpen className="h-4 w-4 text-indigo-600" />
            知识库文档台账（共 {policies.length} 份 · 父块存 PostgreSQL / 子块入 Milvus）
          </h3>
          {isTenant && (
            <span className="inline-flex items-center gap-1 text-[11px] text-amber-700">
              <Lock className="h-3 w-3" />
              租户视图已自动屏蔽内部招商底价规范文档
            </span>
          )}
        </div>
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] text-slate-500">
              <th className="px-4 py-2.5 font-medium">编号 / 版本</th>
              <th className="px-4 py-2.5 font-medium">文档标题与类型</th>
              <th className="px-4 py-2.5 font-medium">权限范围</th>
              <th className="px-4 py-2.5 font-medium">有效期与状态</th>
              <th className="px-4 py-2.5 font-medium">父 / 子分块数</th>
              {!isTenant && <th className="px-4 py-2.5 font-medium">状态管理</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {policies.map((p) => (
              <tr key={p.id} className="hover:bg-slate-50/70">
                <td className="px-4 py-2.5 font-mono text-slate-700">
                  <div className="font-semibold text-slate-900">{p.policy_code}</div>
                  <div className="text-[10px] text-slate-400">{p.version}</div>
                </td>
                <td className="px-4 py-2.5">
                  <div className="font-medium text-slate-900">{p.title}</div>
                  <div className="text-[11px] text-slate-400">
                    {p.doc_type} · {p.category}
                  </div>
                </td>
                <td className="px-4 py-2.5">
                  {p.visibility === 'internal' ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700">
                      <Lock className="h-3 w-3" />
                      仅内部可见
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                      <ShieldCheck className="h-3 w-3" />
                      全员公开
                    </span>
                  )}
                </td>
                <td className="px-4 py-2.5">
                  <div className="font-mono text-[11px] text-slate-600">
                    {p.effective_date} ~ {p.expiry_date}
                  </div>
                  <span
                    className={`mt-0.5 inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      p.status === 'active'
                        ? 'bg-emerald-100 text-emerald-700'
                        : 'bg-slate-200 text-slate-600'
                    }`}
                  >
                    {p.status === 'active' ? '现行有效' : '已废止（检索自动过滤）'}
                  </span>
                </td>
                <td className="px-4 py-2.5 font-mono text-slate-600">
                  {p.parent_chunk_count} 父 / {p.child_chunk_count} 子
                </td>
                {!isTenant && (
                  <td className="px-4 py-2.5">
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={async () => {
                          await updatePolicy(p.id, {
                            status: p.status === 'active' ? 'expired' : 'active',
                          });
                          setFeedback(`文档 ${p.policy_code} 状态已更新并同步 Milvus 索引。`);
                          await loadPolicies();
                        }}
                        className="rounded border border-slate-200 px-2 py-0.5 text-[11px] text-slate-700 hover:bg-slate-100"
                      >
                        {p.status === 'active' ? '设为废止' : '恢复生效'}
                      </button>
                      {currentUser?.role === 'park_admin' && (
                        <button
                          type="button"
                          onClick={async () => {
                            await deletePolicy(p.id);
                            setFeedback(`文档 ${p.policy_code} 及其向量索引已删除。`);
                            await loadPolicies();
                          }}
                          className="rounded border border-rose-200 px-2 py-0.5 text-[11px] text-rose-700 hover:bg-rose-50"
                        >
                          删除
                        </button>
                      )}
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
