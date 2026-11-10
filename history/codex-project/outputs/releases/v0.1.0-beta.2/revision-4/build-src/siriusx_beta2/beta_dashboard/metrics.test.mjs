import test from 'node:test';import assert from 'node:assert/strict';
import {aggregate,percentile,size,density} from './metrics.mjs';
const row=(values={})=>({status:'SENT',strategy:'NO_OP',reason_code:'CACHE_ECONOMICS_UNVERIFIED',
 input_tokens_before:10000,input_tokens_after:10000,duplicate_tokens_removed:0,duplicate_ratio:'0',
 provider_cost_before:'.003',provider_cost_after:'.003',provider_gross_saving:'0',execution_cost:'.00001',
 diagnostic_count_reservations:'.002',modelled_net_saving:'-.00203',modelled_net_saving_zero_latency:'-.00201',
 added_latency_ms:20,quality_status:'PASS',fallback_action:'NONE',provider_ttft_delta_ms:null,...values});
test('negative net is shown while provider savings remain zero',()=>{const metrics=aggregate([row()]);assert.equal(metrics.net,-.00203);assert.equal(metrics.gross,0);assert.equal(metrics.netZero,-.00201);assert.equal(metrics.ttftDelta,null);});
test('weighted token reduction and cohort economics',()=>{const metrics=aggregate([row(),row({input_tokens_before:50000,input_tokens_after:30000,duplicate_tokens_removed:20000,duplicate_ratio:'.4',strategy:'DEDUPLICATE',modelled_net_saving:'.002'})]);assert.equal(metrics.weightedReduction,20000/60000*100);assert.equal(metrics.optimized,1);assert.equal(Object.keys(metrics.cohorts).length,2);});
test('nearest-rank percentiles and explicit missing samples',()=>{assert.equal(percentile([], .95),null);assert.equal(percentile([1,2,3,4,5],.95),5);assert.equal(aggregate([]).best,null);});
test('best, median and worst concern accepted samples only',()=>{const metrics=aggregate([row(),row({strategy:'DEDUPLICATE',modelled_net_saving:'.003'}),row({strategy:'DEDUPLICATE',modelled_net_saving:'.001'})]);assert.equal(metrics.best,.003);assert.equal(metrics.worst,.001);assert.equal(metrics.medianSaving,.001);assert.equal(metrics.noop,1);});
test('cohorts have documented fixed boundaries',()=>{assert.equal(size(8191),'small');assert.equal(size(8192),'medium');assert.equal(size(65536),'very large');assert.equal(density(.04),'<5%');assert.equal(density(.1),'5–15%');assert.equal(density(.25),'15–30%');assert.equal(density(.4),'>30%');});
