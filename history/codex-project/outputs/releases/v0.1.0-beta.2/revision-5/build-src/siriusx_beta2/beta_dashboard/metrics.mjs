// Content-blind view model. Never infer actual invoice/cache pricing.
export function percentile(values, p) {
  if (!values.length) return null;
  const sorted = [...values].sort((a,b)=>a-b);
  return sorted[Math.max(0, Math.ceil(p*sorted.length)-1)];
}
export function size(tokens) { return tokens < 8192 ? 'small' : tokens < 32768 ? 'medium' : tokens < 65536 ? 'large' : 'very large'; }
export function density(ratio) { return ratio < .05 ? '<5%' : ratio < .15 ? '5–15%' : ratio <= .30 ? '15–30%' : '>30%'; }
export function aggregate(rows) {
  if (!Array.isArray(rows) || rows.length > 10000) throw new Error('Metadata rejected');
  const sent=rows.filter(r=>r.status==='SENT'), optimized=sent.filter(r=>r.strategy==='DEDUPLICATE');
  const sum=(list,key)=>list.reduce((n,r)=>n+Number(r[key]??0),0);
  const baseline=sum(sent,'provider_cost_before'), original=sum(sent,'input_tokens_before');
  const overhead=sent.map(r=>r.added_latency_ms).filter(x=>x!==null);
  const savings=optimized.map(r=>Number(r.modelled_net_saving));
  const cohorts={};
  for (const r of sent) {
    const key=`${size(r.input_tokens_before)} / ${r.duplicate_ratio===null?'unknown':density(Number(r.duplicate_ratio))}`;
    cohorts[key]??={requests:0,gross:0,net:0};
    cohorts[key].requests++; cohorts[key].gross+=Number(r.provider_gross_saving??0); cohorts[key].net+=Number(r.modelled_net_saving??0);
  }
  const rejected={};
  for(const r of sent.filter(r=>r.strategy==='NO_OP')) rejected[r.reason_code]=(rejected[r.reason_code]??0)+1;
  return {total:rows.length, optimized:optimized.length, noop:sent.length-optimized.length,
    blocked:rows.filter(r=>r.status==='BLOCKED').length, failed:rows.filter(r=>r.status==='FAILED').length,
    original,forwarded:sum(sent,'input_tokens_after'),removed:sum(sent,'duplicate_tokens_removed'),
    weightedReduction:original?sum(sent,'duplicate_tokens_removed')/original*100:null,
    baseline,after:sum(sent,'provider_cost_after'),gross:sum(sent,'provider_gross_saving'),
    execution:sum(sent,'execution_cost'),preflights:sum(sent,'diagnostic_count_reservations'),
    net:sum(sent,'modelled_net_saving'),netZero:sum(sent,'modelled_net_saving_zero_latency'),
    netPercent:baseline?sum(sent,'modelled_net_saving')/baseline*100:null,
    perRequest:sent.length?sum(sent,'modelled_net_saving')/sent.length:null,
    medianAdded:percentile(overhead,.5),p95Added:percentile(overhead,.95),
    p10:percentile(savings,.1),medianSaving:percentile(savings,.5),p90:percentile(savings,.9),
    best:savings.length?Math.max(...savings):null,worst:savings.length?Math.min(...savings):null,
    pass:sent.filter(r=>r.quality_status==='PASS').length,warn:sent.filter(r=>r.quality_status==='WARN').length,
    fail:sent.filter(r=>r.quality_status==='FAIL').length,
    fallback:sent.filter(r=>r.fallback_action==='RAW_FORWARD').length,
    fallbackRate:sent.length?sent.filter(r=>r.fallback_action==='RAW_FORWARD').length/sent.length:null,
    ttftDelta:percentile(sent.map(r=>r.provider_ttft_delta_ms).filter(x=>x!==null),.5),
    rejected:Object.fromEntries(Object.entries(rejected).map(([key,count])=>[key,{count,percent:sent.length?count/sent.length*100:0}])),cohorts};
}
