import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  FileUp,
  Lock,
  Search,
  ShieldCheck,
} from 'lucide-react';
import {
  deletePolicy,
  fetchPolicies,
  searchPolicies,
  updatePolicy,
  uploadPolicyFile,
} from '../api/client';
import type { PolicyDocument, PolicySearchResponse, UserInfo } from '../types/domain';
import { useToast } from './ToastProvider';

interface PoliciesPageProps {
  currentUser: UserInfo | null;
}

const FREQUENT_QUERIES = [
  '高新技术企业入驻研发办公租金补贴条件',
  '专精特新企业研发资助与人才奖励标准',
  '园区中央空调与强弱电物业维保范围',
  '入驻企业二次装修审批与消防办理流程',
];

export function PoliciesPage({ currentUser }: PoliciesPageProps) {
  const { pushToast } = useToast();
  const [policies, setPolicies] = useState<PolicyDocument[]>([]);
  const [query, setQuery] = useState('');
  const [docTypeFilter, setDocTypeFilter] = useState('');
  const [searchResult, setSearchResult] = useState<PolicySearchResponse | null>(null);
  const [searching, setSearching] = useState(false);

  const [showUpload, setShowUpload] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [policyCode, setPolicyCode] = useState('');
  const [title, setTitle] = useState('');
  const [docType, setDocType] = useState('产业扶持政策');
  const [visibility, setVisibility] = useState('public');
  const [uploading, setUploading] = useState(false);

  const isTenant = currentUser?.role === 'tenant_user';

  async function loadPolicies() {
    try {
      setPolicies(await fetchPolicies());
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
    try {
      const res = await searchPolicies({
        query: q,
        doc_type: docTypeFilter || undefined,
        top_k: 4,
      });
      setSearchResult(res);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '检索失败', 'error');
    } finally {
      setSearching(false);
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !policyCode.trim() || !title.trim()) return;
    setUploading(true);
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
      pushToast('政策文档已发布并纳入智能知识库');
      await loadPolicies();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '文档上传失败', 'error');
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="space-y-5">
      {/* 智能政策检索区 */}
      <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">现行政策与服务规范检索</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              自动优先匹配园区现行有效条款并附文号出处，已废止政策不参与推荐。
            </p>
          </div>
          {!isTenant && (
            <button
              type="button"
              onClick={() => setShowUpload((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <FileUp className="h-3.5 w-3.5" />
              上传政策文档
            </button>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSearch();
          }}
          className="mt-3.5 flex flex-wrap gap-2"
        >
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入关心的补贴政策、入驻条件、物业维保范围或办事指南…"
            className="min-w-[260px] flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs focus:border-indigo-500 focus:bg-white focus:outline-none"
          />
          <select
            value={docTypeFilter}
            onChange={(e) => setDocTypeFilter(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700"
          >
            <option value="">全部分类</option>
            <option value="产业扶持政策">产业扶持政策</option>
            <option value="招商与入驻规则">招商与入驻规则</option>
            <option value="企业服务与物业维保规范">企业服务与物业维保规范</option>
            <option value="物业与安全应急指南">物业与安全应急指南</option>
          </select>
          <button
            type="submit"
            disabled={searching || !query.trim()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <Search className="h-3.5 w-3.5" />
            {searching ? '检索中…' : '检索条款'}
          </button>
        </form>

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-slate-400">高频查询：</span>
          {FREQUENT_QUERIES.map((sq) => (
            <button
              key={sq}
              type="button"
              onClick={() => {
                setQuery(sq);
                void handleSearch(sq);
              }}
              className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] text-slate-600 transition-colors hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
            >
              {sq}
            </button>
          ))}
        </div>

        {/* 上传表单抽屉 */}
        {showUpload && !isTenant && (
          <form
            onSubmit={(e) => void handleUpload(e)}
            className="mt-4 grid grid-cols-1 gap-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 md:grid-cols-5"
          >
            <input
              value={policyCode}
              onChange={(e) => setPolicyCode(e.target.value)}
              placeholder="政策文号（如 POL-2026-08）"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
              required
            />
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="政策标题"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
              required
            />
            <select
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            >
              <option value="产业扶持政策">产业扶持政策</option>
              <option value="招商与入驻规则">招商与入驻规则</option>
              <option value="企业服务与物业维保规范">企业服务与物业维保规范</option>
              <option value="物业与安全应急指南">物业与安全应急指南</option>
            </select>
            <select
              value={visibility}
              onChange={(e) => setVisibility(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            >
              <option value="public">公开可见（含企业租户）</option>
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
                className="shrink-0 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                {uploading ? '发布中' : '发布'}
              </button>
            </div>
          </form>
        )}

        {/* 检索结果区 */}
        {searchResult && (
          <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
            {!searchResult.evidence_sufficient ? (
              <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <div className="font-semibold">暂未匹配到现行适用条款</div>
                  <p className="mt-1 leading-relaxed">{searchResult.fallback_notice}</p>
                </div>
              </div>
            ) : (
              <div className="space-y-2.5">
                {searchResult.hits.map((hit, idx) => (
                  <div
                    key={`${hit.policy_code}-${idx}`}
                    className="rounded-xl border border-slate-200/80 bg-slate-50/50 p-4 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="font-semibold text-slate-900">{hit.citation}</div>
                      <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700">
                        相关度 {Math.min(99, Math.round(hit.rerank_score * 100))}%
                      </span>
                    </div>
                    <p className="mt-2 whitespace-pre-wrap leading-relaxed text-slate-700">
                      {hit.parent_content}
                    </p>
                    <div className="mt-2 text-[11px] text-slate-400">
                      分类：{hit.doc_type} · 有效期：{hit.effective_date} 至 {hit.expiry_date}
                    </div>
                  </div>
                ))}
                {searchResult.disclaimer && (
                  <div className="text-[11px] text-slate-400">※ {searchResult.disclaimer}</div>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      {/* 政策文档库台账 */}
      <section className="overflow-x-auto rounded-2xl border border-slate-200/80 bg-white shadow-2xs">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
          <h3 className="flex items-center gap-2 text-xs font-semibold text-slate-900">
            <BookOpen className="h-4 w-4 text-indigo-600" />
            政策与规范文库（共 {policies.length} 份）
          </h3>
          {isTenant && (
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
              <Lock className="h-3 w-3" />
              已展示全部面向入驻企业公开的政策文档
            </span>
          )}
        </div>
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] text-slate-500">
              <th className="px-5 py-2.5 font-medium">政策文号</th>
              <th className="px-5 py-2.5 font-medium">文档名称与分类</th>
              <th className="px-5 py-2.5 font-medium">可见范围</th>
              <th className="px-5 py-2.5 font-medium">有效期限</th>
              <th className="px-5 py-2.5 font-medium">状态</th>
              {!isTenant && <th className="px-5 py-2.5 font-medium">操作</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {policies.map((p) => (
              <tr key={p.id} className="hover:bg-slate-50/60">
                <td className="px-5 py-3 font-mono font-semibold text-slate-800">
                  {p.policy_code}
                </td>
                <td className="px-5 py-3">
                  <div className="font-medium text-slate-900">{p.title}</div>
                  <div className="text-[11px] text-slate-400">
                    {p.doc_type} · {p.category}
                  </div>
                </td>
                <td className="px-5 py-3">
                  {p.visibility === 'internal' ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                      <Lock className="h-3 w-3" />
                      仅内部
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                      <ShieldCheck className="h-3 w-3" />
                      公开
                    </span>
                  )}
                </td>
                <td className="px-5 py-3 font-mono text-[11px] text-slate-600">
                  {p.effective_date} ~ {p.expiry_date}
                </td>
                <td className="px-5 py-3">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      p.status === 'active'
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {p.status === 'active' ? '现行有效' : '已废止'}
                  </span>
                </td>
                {!isTenant && (
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={async () => {
                          await updatePolicy(p.id, {
                            status: p.status === 'active' ? 'expired' : 'active',
                          });
                          pushToast(`文档 ${p.policy_code} 状态已更新`);
                          await loadPolicies();
                        }}
                        className="rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] text-slate-700 hover:bg-slate-50"
                      >
                        {p.status === 'active' ? '停用' : '启用'}
                      </button>
                      {currentUser?.role === 'park_admin' && (
                        <button
                          type="button"
                          onClick={async () => {
                            await deletePolicy(p.id);
                            pushToast(`文档 ${p.policy_code} 已删除`);
                            await loadPolicies();
                          }}
                          className="rounded-lg border border-rose-200 px-2.5 py-1 text-[11px] text-rose-600 hover:bg-rose-50"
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
