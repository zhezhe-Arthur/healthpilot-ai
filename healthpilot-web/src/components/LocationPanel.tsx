import { useCallback, useState } from 'react';
import { Button, Input, Popconfirm, Select, Space } from 'antd';
import { geoApi, locationApi } from '../api/healthManagement';
import { type ApiError, toApiError } from '../api/client';
import { useResource } from '../hooks/useResource';
import type { GeoRegion } from '../types/healthManagement';
import { ErrorNotice, Loading } from './Feedback';

function RegionLevel({
  parent,
  depth,
  select,
}: {
  parent?: number;
  depth: number;
  select: (region: GeoRegion) => void;
}) {
  const load = useCallback(
    (signal: AbortSignal) =>
      parent === undefined
        ? geoApi.countries(signal)
        : geoApi.children(parent, signal),
    [parent],
  );
  const regions = useResource(load);
  const [current, setCurrent] = useState<GeoRegion>();
  const label = ['国家或地区', '省级区域', '市级区域', '区县'][depth];
  return (
    <>
      <ErrorNotice error={regions.error} retry={regions.reload} />
      <Select
        aria-label={label}
        placeholder={label}
        value={current?.id}
        loading={regions.loading}
        disabled={regions.loading || !!regions.error}
        showSearch={{ optionFilterProp: 'label' }}
        options={regions.data?.map((region) => ({
          value: region.id,
          label: region.displayName,
        }))}
        onChange={(id: number) => {
          const next = regions.data?.find((region) => region.id === id);
          if (next) {
            setCurrent(next);
            select(next);
          }
        }}
      />
      {current?.hasChildren && depth < 3 && (
        <RegionLevel
          key={current.id}
          parent={current.id}
          depth={depth + 1}
          select={select}
        />
      )}
    </>
  );
}

function RegionSearch({ select }: { select: (region: GeoRegion) => void }) {
  const [keyword, setKeyword] = useState('');
  const load = useCallback(
    (signal: AbortSignal) =>
      keyword ? geoApi.search(keyword, 20, signal) : Promise.resolve([]),
    [keyword],
  );
  const results = useResource(load);
  return (
    <div className="management-stack">
      <Input.Search
        aria-label="搜索地理区域"
        placeholder="中文、英文或地理别名"
        enterButton="搜索地区"
        maxLength={100}
        onSearch={(value) => setKeyword(value.trim())}
      />
      <ErrorNotice error={results.error} retry={results.reload} />
      {keyword &&
        (results.loading ? (
          <Loading />
        ) : (
          results.data &&
          (results.data.length ? (
            <Space vertical>
              {results.data.map((result) => (
                <Button
                  key={result.region.id}
                  disabled={!result.region.selectable}
                  onClick={() => select(result.region)}
                >
                  {result.fullName}
                </Button>
              ))}
            </Space>
          ) : (
            <p>没有匹配的地区。</p>
          ))
        ))}
    </div>
  );
}

function RegionPicker({ saved }: { saved: () => void }) {
  const [search, setSearch] = useState(false);
  const [region, setRegion] = useState<GeoRegion>();
  const [error, setError] = useState<ApiError>();
  const [busy, setBusy] = useState(false);
  const load = useCallback(
    (signal: AbortSignal) =>
      region ? geoApi.detail(region.id, signal) : Promise.resolve(null),
    [region],
  );
  const detail = useResource(load);
  async function save() {
    if (!detail.data?.region.selectable || busy) return;
    setBusy(true);
    setError(undefined);
    try {
      await locationApi.save(detail.data.region.id);
      saved();
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="management-stack">
      <Button
        disabled={busy}
        onClick={() => {
          setRegion(undefined);
          setSearch(!search);
        }}
      >
        {search ? '按行政层级选择' : '按地名搜索'}
      </Button>
      <fieldset className="management-fieldset" disabled={busy}>
        {search ? (
          <RegionSearch select={setRegion} />
        ) : (
          <div className="form-grid">
            <RegionLevel depth={0} select={setRegion} />
          </div>
        )}
      </fieldset>
      <ErrorNotice error={detail.error} retry={detail.reload} />
      <ErrorNotice error={error} />
      {detail.data && (
        <>
          <p>
            {detail.data.fullName}
            {detail.data.timezone && ` · ${detail.data.timezone}`}
          </p>
          {!detail.data.region.selectable && <p>请选择下一级可用区域。</p>}
          {detail.data.region.selectable && (
            <Popconfirm
              title={`确认所在地为 ${detail.data.fullName}？`}
              okText="确认保存"
              cancelText="取消"
              onConfirm={save}
            >
              <Button type="primary" loading={busy}>
                保存所在地
              </Button>
            </Popconfirm>
          )}
        </>
      )}
    </div>
  );
}

export function LocationPanel() {
  const current = useResource(locationApi.get);
  const [editing, setEditing] = useState(false);
  return (
    <section className="panel form-panel management-stack" id="location">
      <h2>所在地</h2>
      <ErrorNotice error={current.error} retry={current.reload} />
      {current.loading && <Loading />}
      {current.data && (
        <p>
          {current.data.available && current.data.location
            ? `${current.data.location.fullName}${current.data.location.timezone ? ' · ' + current.data.location.timezone : ''}`
            : current.data.configured
              ? '已保存的地区已不可用，请重新选择。'
              : '尚未配置所在地。'}
        </p>
      )}
      <Button onClick={() => setEditing(!editing)}>
        {editing ? '关闭选择' : '选择所在地'}
      </Button>
      {editing && (
        <RegionPicker
          saved={() => {
            setEditing(false);
            current.reload();
          }}
        />
      )}
    </section>
  );
}
