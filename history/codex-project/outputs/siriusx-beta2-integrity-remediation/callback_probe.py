"""Offline regression callbacks. Always external, isolated by frozen dispatch."""
from siriusx_optimizer.evaluation import SemanticCheck, SemanticSummary
from siriusx_optimizer.enums import QualityStatus


class ConfiguredEvaluator:
    def __init__(self,status):
        self.status=status

    def evaluate(self,original,optimized):
        status=QualityStatus(self.status)
        summary={QualityStatus.PASS:SemanticSummary.VERIFIED,QualityStatus.FAIL:SemanticSummary.MISMATCH,
            QualityStatus.WARN:SemanticSummary.INCONCLUSIVE,QualityStatus.UNKNOWN:SemanticSummary.INCONCLUSIVE}[status]
        return SemanticCheck(status=status,confidence=.8,summary=summary)


class FailingEvaluator:
    def evaluate(self,original,optimized):
        raise RuntimeError('SYNTHETIC_UNICODE_秘密_गुप्त_🔐')
