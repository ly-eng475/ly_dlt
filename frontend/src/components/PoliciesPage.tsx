import { useEffect, useState } from 'react';
import { FileText, Search, Trash2, Upload } from 'lucide-react';
import {
  deletePolicyDocument,
  fetchPolicies,
  searchPolicies,
  uploadPolicyDocument,
} from '../api/client';
import type { PolicyDocument, PolicySearchHit, UserInfo } from '../types/domain';

interface PoliciesPageProps {
  currentUser: UserInfo | null;
  onDataChanged: () => void;
}

export function PoliciesPage({ currentUser, onDataChanged }: PoliciesPageProps) {
  const [policies, setPolicies] = useState<PolicyDocument[]>([]);
  const [query, setQuery] = useState('人工智能 高新技术企业 首年租金补贴');
  const [hits, setHits] = useState<PolicySearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [policyCode, setPolicyCode] = useState('');
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState('租金补贴');
  const [industries, setIndustries] = useState('全行业');
  const [maxAmount, setMaxAmount] = useState('50');
  const [file, setFile] = useState<File | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadPolicies() {
    const list = await fetchPolicies();
    setPolicies(list);
  }

  useEffect(() => {
    void loadPolicies();
  }, []);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    try {
      const res = await searchPolicies({ query: query.trim(), top_k: 4 });
      setHits(res.hits);
    } catch (err) {
      setError(err instanceof Error ? err.message : '检索失败');
    } finally {
      setSearching(false);
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      setError('请选择 .md / .txt / .pdf 政策文件');
      return;
    }
    setError(null);
    setNotice(null);
    const formData = new FormData();
    formData.append('file', file);
    formData.append('policy_code', policyCode);
    formData.append('title', title);
    formData.append('category', category);
    formData.append('applicable_industries', industries);
    formData.append('max_subsidy_amount', maxAmount);
    try {
      const created = await uploadPolicyDocument(formData);
      setNotice(`已上传并向量切片入库《${created.title}》（${created.chunk_count} 个切片）`);
      setPolicyCode('');
      setTitle('');
      setFile(null);
      setShowUpload(false);
      await loadPolicies();
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '上传政策文档失败');
    }
  }

  async function handleDelete(id: number) {
    setError(null);
    try {
      await deletePolicyDocument(id);
      setNotice('政策文档及 Milvus 向量索引已删除');
      await loadPolicies();
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败');
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      {/* Milvus 混合语义检索栏 */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Milvus 产业政策知识库混合检索（RAG）
            </h2>
            <p className="text-xs text-slate-500">
              支持向量语义相似度 + 行业/资质/楼宇类型元数据过滤，返回带原文出处的条款片段。
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowUpload((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
          >
            <Upload className="h-3.5 w-3.5" />
            上传政策文档（MD / TXT / PDF）
          </button>
        </div>

        <form onSubmit={(e) => void handleSearch(e)} className="flex gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入行业、资质或补贴关键词，例如：机器人 厂房改造 租金补贴"
            className="flex-1 rounded-lg border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={searching}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <Search className="h-3.5 w-3.5" />
            {searching ? '检索中...' : '语义检索'}
          </button>
        </form>

        {hits.length > 0 && (
          <div className="mt-4 space-y-2.5">
            <div className="text-xs font-semibold text-slate-700">命中条款（{hits.length}）</div>
            {hits.map((hit) => (
              <div
                key={`${hit.policy_id}-${hit.chunk_index}`}
                className="rounded-lg border border-indigo-100 bg-indigo-50/40 p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900">
                    [{hit.policy_code}] {hit.title}
                  </div>
                  <span className="rounded-full bg-white px-2 py-0.5 font-mono text-[11px] font-medium text-indigo-700 ring-1 ring-indigo-200">
                    相关度 {(hit.score * 100).toFixed(1)}%
                  </span>
                </div>
                <p className="mt-1.5 leading-relaxed text-slate-700">{hit.snippet}</p>
                <div className="mt-1.5 text-[11px] text-slate-500">
                  类别：{hit.category} · 单家上限：{hit.max_subsidy_amount} 万元
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {(notice || error) && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs font-medium ${
            error
              ? 'border-rose-200 bg-rose-50 text-rose-700'
              : 'border-emerald-200 bg-emerald-50 text-emerald-700'
          }`}
        >
          {error || notice}
        </div>
      )}

      {/* 上传新政策表单 */}
      {showUpload && (
        <form
          onSubmit={(e) => void handleUpload(e)}
          className="grid gap-3 rounded-xl border border-slate-200 bg-white p-5 text-xs shadow-sm md:grid-cols-3"
        >
          <input
            placeholder="政策编号（如 XH-POL-2026-07）"
            value={policyCode}
            onChange={(e) => setPolicyCode(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-2"
            required
          />
          <input
            placeholder="政策标题"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-2"
            required
          />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-2"
          >
            <option value="租金补贴">租金补贴</option>
            <option value="研发资助">研发资助</option>
            <option value="人才奖励">人才奖励</option>
            <option value="税收返还">税收返还</option>
            <option value="入驻扶持">入驻扶持</option>
          </select>
          <input
            placeholder="适用行业（逗号分隔）"
            value={industries}
            onChange={(e) => setIndustries(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-2"
          />
          <input
            type="number"
            placeholder="单家补贴上限（万元）"
            value={maxAmount}
            onChange={(e) => setMaxAmount(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-2"
          />
          <input
            type="file"
            accept=".md,.txt,.pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="rounded-lg border border-slate-200 px-2 py-1.5"
            required
          />
          <div className="md:col-span-3 flex justify-end">
            <button
              type="submit"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700"
            >
              解析切片并写入 Milvus
            </button>
          </div>
        </form>
      )}

      {/* 政策台账列表 */}
      <div className="grid gap-4 md:grid-cols-2">
        {policies.map((p) => (
          <article
            key={p.id}
            className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 shrink-0 text-indigo-600" />
                  <h3 className="text-sm font-semibold text-slate-900">{p.title}</h3>
                </div>
                {currentUser?.role === 'admin' && (
                  <button
                    type="button"
                    onClick={() => void handleDelete(p.id)}
                    className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    title="删除政策"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-600">
                  {p.policy_code}
                </span>
                <span className="rounded bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700">
                  {p.category}
                </span>
                <span className="rounded bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700">
                  最高 {p.max_subsidy_amount} 万元
                </span>
                <span className="text-slate-400">Milvus 切片：{p.chunk_count}</span>
              </div>
              <p className="mt-2.5 line-clamp-3 text-xs leading-relaxed text-slate-600">
                {p.content}
              </p>
            </div>
            <div className="mt-3 border-t border-slate-100 pt-2 text-[11px] text-slate-400">
              适用行业：{p.applicable_industries.join(' / ')} · 有效期至 {p.expiry_date}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
