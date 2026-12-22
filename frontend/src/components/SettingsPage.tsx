import { useEffect, useState } from 'react';
import { Cpu, Save } from 'lucide-react';
import { fetchRuntimeSettings, updateRuntimeSettings } from '../api/client';
import type { RuntimeSettings, UserInfo } from '../types/domain';

interface SettingsPageProps {
  currentUser: UserInfo | null;
  onSettingsUpdated: () => void;
}

export function SettingsPage({ currentUser, onSettingsUpdated }: SettingsPageProps) {
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [llmBaseUrl, setLlmBaseUrl] = useState('');
  const [llmApiKey, setLlmApiKey] = useState('');
  const [llmModel, setLlmModel] = useState('deepseek-chat');
  const [embBaseUrl, setEmbBaseUrl] = useState('');
  const [embApiKey, setEmbApiKey] = useState('');
  const [embModel, setEmbModel] = useState('text-embedding-v3');
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const data = await fetchRuntimeSettings();
        setSettings(data);
        setLlmBaseUrl(data.llm_base_url);
        setLlmModel(data.llm_model);
        setEmbBaseUrl(data.embedding_base_url);
        setEmbModel(data.embedding_model);
      } catch (err) {
        setError(err instanceof Error ? err.message : '读取系统设置失败');
      }
    })();
  }, [currentUser]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const payload: Record<string, string> = {
      llm_base_url: llmBaseUrl,
      llm_model: llmModel,
      embedding_base_url: embBaseUrl,
      embedding_model: embModel,
    };
    if (llmApiKey.trim()) payload.llm_api_key = llmApiKey.trim();
    if (embApiKey.trim()) payload.embedding_api_key = embApiKey.trim();
    try {
      const updated = await updateRuntimeSettings(payload);
      setSettings(updated);
      setLlmApiKey('');
      setEmbApiKey('');
      setNotice(`模型配置已保存，当前运行模式：${updated.llm_engine_label}`);
      onSettingsUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败（仅园区管理员可修改）');
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Cpu className="h-5 w-5 text-indigo-600" />
            <div>
              <h2 className="text-sm font-semibold text-slate-900">大模型与向量 API 接入配置</h2>
              <p className="text-xs text-slate-500">
                支持 DeepSeek / 通义千问 / OpenAI 等任意 OpenAI 兼容协议；留空时自动启用内置本地引擎。
              </p>
            </div>
          </div>
          <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">
            {settings?.llm_engine_label ?? '内置本地引擎'}
          </span>
        </div>

        <form onSubmit={(e) => void handleSave(e)} className="mt-5 space-y-4 text-xs">
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block font-medium text-slate-700">LLM Base URL</label>
              <input
                value={llmBaseUrl}
                onChange={(e) => setLlmBaseUrl(e.target.value)}
                placeholder="例如：https://api.deepseek.com/v1"
                className="w-full rounded-lg border border-slate-200 px-3 py-2"
              />
            </div>
            <div>
              <label className="mb-1 block font-medium text-slate-700">LLM 模型名称</label>
              <input
                value={llmModel}
                onChange={(e) => setLlmModel(e.target.value)}
                className="w-full rounded-lg border border-slate-200 px-3 py-2"
              />
            </div>
            <div className="md:col-span-2">
              <label className="mb-1 block font-medium text-slate-700">
                LLM API Key {settings?.llm_has_api_key ? `（已配置：${settings.llm_api_key_masked}）` : ''}
              </label>
              <input
                type="password"
                value={llmApiKey}
                onChange={(e) => setLlmApiKey(e.target.value)}
                placeholder="留空则保持原有密钥不变"
                className="w-full rounded-lg border border-slate-200 px-3 py-2"
              />
            </div>
          </div>

          <div className="border-t border-slate-100 pt-4">
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <label className="mb-1 block font-medium text-slate-700">Embedding Base URL</label>
                <input
                  value={embBaseUrl}
                  onChange={(e) => setEmbBaseUrl(e.target.value)}
                  placeholder="可选，留空使用内置本地中文向量引擎"
                  className="w-full rounded-lg border border-slate-200 px-3 py-2"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium text-slate-700">Embedding 模型名</label>
                <input
                  value={embModel}
                  onChange={(e) => setEmbModel(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2"
                />
              </div>
              <div className="md:col-span-2">
                <label className="mb-1 block font-medium text-slate-700">
                  Embedding API Key{' '}
                  {settings?.embedding_has_api_key ? `（已配置：${settings.embedding_api_key_masked}）` : ''}
                </label>
                <input
                  type="password"
                  value={embApiKey}
                  onChange={(e) => setEmbApiKey(e.target.value)}
                  placeholder="留空则保持原有密钥不变"
                  className="w-full rounded-lg border border-slate-200 px-3 py-2"
                />
              </div>
            </div>
          </div>

          {(notice || error) && (
            <div
              className={`rounded-lg border px-3 py-2 font-medium ${
                error
                  ? 'border-rose-200 bg-rose-50 text-rose-700'
                  : 'border-emerald-200 bg-emerald-50 text-emerald-700'
              }`}
            >
              {error || notice}
            </div>
          )}

          <div className="flex items-center justify-between pt-2">
            <span className="text-[11px] text-slate-400">
              当前角色：{currentUser?.role_label ?? '未登录'}（保存需园区管理员权限）
            </span>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700"
            >
              <Save className="h-3.5 w-3.5" />
              保存配置
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
