from pathlib import Path
import shutil

root=Path(__file__).resolve().parent.parent
source=root/'outputs/siriusx-beta'
release=root/'outputs/releases/v0.1.0-beta.1'
context=release/'container'
context.mkdir(parents=True,exist_ok=True)
for name in ('siriusx_beta','beta_dashboard'):
    shutil.copytree(source/name,context/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.test.mjs'))
for name in ('Dockerfile.beta','PARENT_LEDGER_PIN.json'):
    shutil.copyfile(source/name,context/name)
(context/'.dockerignore').write_text('**\n!Dockerfile.beta\n!PARENT_LEDGER_PIN.json\n!siriusx_beta/\n!siriusx_beta/*.py\n!beta_dashboard/\n!beta_dashboard/*\n',encoding='utf-8')
print('BETA_CONTAINER_CONTEXT_PREPARED_NO_PROVIDER_CALLS')
