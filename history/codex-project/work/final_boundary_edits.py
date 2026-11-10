from pathlib import Path
root=Path(__file__).resolve().parent.parent/'outputs'/'siriusx'
p=root/'siriusx_optimizer/gateway/pipeline.py'
s=p.read_text()
s=s.replace('invoke_method, is_isolated_binding', 'invoke_method, invoke_callback, is_isolated_binding, is_internal_strategy')
s=s.replace('class CandidateSource(Protocol):', '_REVIEWED_ANALYZER = analyze_request\n\n\nclass CandidateSource(Protocol):')
s=s.replace('"""Trusted synchronous local plugin; no retention, logging, or transmission."""', '"""Synchronous extension; supervised isolation and no retention required."""')
# Unknown strategy descriptors must never execute during configuration/inventory.
s=s.replace('len({item.strategy for item in implementations})', 'len({_strategy_identity(item) for item in implementations})')
s=s.replace('{item.strategy: item for item in implementations}', '{_strategy_identity(item): item for item in implementations}')
s=s.replace('bindings.extend((executor, getattr(executor, "_compressor", None), getattr(executor, "_adapter", None)))', 'bindings.append(executor)\n            if is_internal_strategy(executor):\n                bindings.extend((getattr(executor, "_compressor", None), getattr(executor, "_adapter", None)))')
s=s.replace('bindings.extend((getattr(executor, "_compressor", None), getattr(executor, "_adapter", None)))', 'bindings.extend((getattr(executor, "_compressor", None), getattr(executor, "_adapter", None)))')
s=s.replace('        # Classification does not retrofit isolation onto legacy callbacks.', '        # Classification is descriptive; execution uses the authoritative dispatcher.')
s=s.replace('                features = analyze_request(payload, capabilities=', '                analyzer = _REVIEWED_ANALYZER if analyze_request is _REVIEWED_ANALYZER else None\n                arguments = dict(capabilities=')
s=s.replace('estimated_cache_hit_probability=self.estimated_cache_hit_probability))\n        except AnalysisError:', 'estimated_cache_hit_probability=self.estimated_cache_hit_probability))\n                features = analyzer(payload, **arguments) if analyzer is not None else invoke_callback(analyze_request, payload, **arguments)\n        except PluginExecutionError:\n            raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422) from None\n        except AnalysisError:')
# All orchestrator method calls resolve reviewed function snapshots.
for method in ['preflight','plugin_supervisors','authorize_dispatch','_current_features','_raw_fallback']:
    s=s.replace(f'self.{method}()', f'invoke_method(self, "{method}")')
    s=s.replace(f'self.{method}(', f'invoke_method(self, "{method}", ')
s=s.replace('        except Exception:\n            optimizer_failed = True\n        if optimizer_failed:\n            return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.OPTIMIZER_FAILED)\n', '        except PluginExecutionError as error:\n            optimizer_failed = True\n            plugin_failure = error.metadata\n        except Exception:\n            optimizer_failed = True\n        if optimizer_failed:\n            return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.OPTIMIZER_FAILED, plugin_failure)\n')
helper='''def _strategy_identity(value):
    # Class namespaces are inspected without invoking strategy properties.
    from abc import ABCMeta
    cls = type(value)
    if type(cls) is not type and type(cls) is not ABCMeta:
        raise ValueError("Typed strategy identity required")
    for base in type.__getattribute__(cls, "__mro__"):
        namespace = type.__getattribute__(base, "__dict__")
        if "strategy" in namespace:
            identity = namespace["strategy"]
            if type(identity) is Strategy:
                return identity
            break
    raise ValueError("Typed strategy identity required")


'''
s=s.replace('class GatewayPipeline:',helper+'class GatewayPipeline:')
p.write_text(s)
p=root/'siriusx_optimizer/plugins/legacy_codec.py'
s=p.read_text().replace('    from ..tool_integrity import ToolProtocol', '    from ..tool_integrity import ToolProtocol\n    from ..analyzer import AnalysisContext\n    from ..gateway.security import SecurityDecision')
# Avoid introducing optional HTTP dependencies to codec/core: SecurityDecision
# module only needed for security plugins. Existing gateway is optional.
s=s.replace('    from ..gateway.security import SecurityDecision', '')
s=s.replace('        ChunkPermissions, StructureConfig, ToolProtocol, StrategyExecutionResult, ExecutionDiagnostics)', '        ChunkPermissions, StructureConfig, ToolProtocol, AnalysisContext, StrategyExecutionResult, ExecutionDiagnostics)')
p.write_text(s)
p=root/'siriusx_optimizer/gateway/providers.py'
s=p.read_text()+'\n\nfrom ..plugins.execution import _register_internal_type\n_register_internal_type(ProviderHTTP)\n'
p.write_text(s)
p=root/'siriusx_optimizer/gateway/app.py'
s=p.read_text().replace('from .budgets import offload_prepare','from .budgets import offload_prepare\nfrom ..plugins.execution import invoke_method')
s=s.replace('await anyio.to_thread.run_sync(GatewayPipeline.shutdown_plugins, pipeline)', 'await anyio.to_thread.run_sync(invoke_method, pipeline, "shutdown_plugins")')
s=s.replace('GatewayPipeline.preflight(pipeline)', 'invoke_method(pipeline, "preflight")')
s=s.replace('GatewayPipeline.authorize_dispatch(pipeline, prepared)', 'invoke_method(pipeline, "authorize_dispatch", prepared)')
s=s.replace('ProviderHTTP.open(provider_http,', 'invoke_method(provider_http, "open",')
p.write_text(s)
p=root/'siriusx_optimizer/gateway/streaming.py'
s=p.read_text().replace('    from .providers import ProviderHTTP\n    from .budgets import offload_prepare\n','')
s=s.replace('for function in (ProviderHTTP.open, offload_prepare, read_response)', 'for function in _APPROVED_OPERATIONS')
s+='\n\nfrom .providers import ProviderHTTP\nfrom .budgets import offload_prepare\n_APPROVED_OPERATIONS = (ProviderHTTP.open, offload_prepare, read_response)\n'
p.write_text(s)
