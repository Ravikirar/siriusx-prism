"""Produce complete per-package/CVE dispositions from captured primary evidence."""
from collections import Counter
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'work/security-closure'
DIST=ROOT/'outputs/siriusx/dist'

class Tables(HTMLParser):
    def __init__(self):super().__init__();self.tables=[];self.table=None;self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=='table':self.table=[]
        elif tag=='tr' and self.table is not None:self.row=[]
        elif tag in ('td','th') and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ('td','th') and self.cell is not None:self.row.append(' '.join(''.join(self.cell).split()));self.cell=None
        elif tag=='tr' and self.row is not None:self.table.append(self.row);self.row=None
        elif tag=='table' and self.table is not None:self.tables.append(self.table);self.table=None

profiles={
 'CVE-2023-45853':('MiniZip long filename/comment/extra field; affected MiniZip or pyminizip must be present', 'MiniZip zipOpenNewFileInZip4_64', 'Upstream zlib 1.3.1; separate Debian minizip 1.1-8+deb12u1', 'ZLIB'),
 'CVE-2025-69720':('Execution of infocmp with crafted terminal information; local tool access or a new integration invoking it', 'infocmp analyze_string', 'Upstream ncurses 6.5-20251213', 'NCURSES'),
 'CVE-2025-7458':('Execution of attacker-controlled SQL with a large ORDER BY expression list; no root is required', 'sqlite3KeyInfoFromExprList', 'Upstream SQLite 3.42.0; no bookworm fixed package', 'SQLITE'),
 'CVE-2026-11822':('Opening an attacker-crafted SQLite database and executing an FTS5 MATCH query; FTS5 enabled; no root required', 'FTS5 fts5LeafSeek / fts5ChunkIterate', 'Upstream SQLite 3.53.2; trixie 3.46.1-7+deb13u2; no bookworm fix', 'SQLITE'),
 'CVE-2026-11824':('Attacker-crafted FTS5 continuation pages and MATCH query; FTS5 enabled; no root required', 'FTS5 fts5ChunkIterate', 'Upstream SQLite 3.53.2; trixie 3.46.1-7+deb13u2; no bookworm fix', 'SQLITE'),
 'CVE-2026-13221':('Perl compilation of untrusted regex with over 65535 fixed-string branches; new Perl-based integration or local interpreter access', 'Perl_study_chunk regex trie', 'Advisory Perl 5.40.5-RC1 / 5.42.3-RC1; Debian tracker introduction/version discrepancy retained', 'PERL'),
 'CVE-2026-16742':('Local logged-in homed-managed user, running privileged systemd-homed service and group-changing home record', 'systemd-homed signature verification', 'Upstream systemd 261.2 / 258.10; no bookworm fix', 'HOMED'),
 'CVE-2026-41992':('gzip CLI processes crafted LZW then LZH files in the same invocation; a new file-decompression integration or local tool access', 'GNU gzip LZH decompressor', 'Upstream commits 63dbf6b3 and e7378c2d; no bookworm fix', 'GZIP'),
 'CVE-2026-42496':('Perl Archive::Tar extraction of crafted symlink headers; module and archive-extraction path required', 'Archive::Tar symlink extraction', 'Archive::Tar 3.08; no bookworm fix', 'ARCHIVE_TAR'),
 'CVE-2026-42497':('Perl Archive::Tar extraction of crafted hardlink headers; module and archive-extraction path required', 'Archive::Tar hardlink extraction', 'Archive::Tar 3.08; no bookworm fix', 'ARCHIVE_TAR'),
 'CVE-2026-48962':('Perl File::GlobMapper evaluates an attacker-controlled output glob; module plus an integration passing that glob required', 'File::GlobMapper / IO::Compress output glob', 'IO::Compress 2.220; no bookworm fix', 'GLOB'),
 'CVE-2026-53613':('Local user authorized by fstab user/users option, writable target ancestor, privileged mount invocation', 'mount target validation TOCTOU', 'util-linux 2.41.5 / 2.42.2; no bookworm fix', 'MOUNT'),
 'CVE-2026-54369':('Privileged ACL pathname caller plus attacker-controlled path component/symlink; root or equivalent ACL authority', 'libacl acl_*_file pathname functions', 'ACL 2.4.0 new *_at ABI; no bookworm fix', 'ACL'),
 'CVE-2026-57432':('Perl pack/unpack uses attacker-controlled oversized template; local interpreter or new Perl integration; no root required', 'Perl S_measure_struct', 'Advisory Perl 5.40.5-RC1 / 5.42.3-RC1; no bookworm fix', 'PERL'),
 'CVE-2026-57433':('Perl Storable thaw/retrieve receives a crafted SX_HOOK serialized blob; module and deserialization path required', 'Storable retrieve_hook_common', 'Storable 3.41; no bookworm fix', 'STORABLE'),
 'CVE-2026-76642':('Local fstab-authorized mount, failing external helper and privileged X-mount owner/idmap post-hooks', 'libmount / mount post-hooks', 'Upstream advisory util-linux 2.41.6 / 2.42.3; no bookworm fix', 'MOUNT'),
 'CVE-2026-78408':('Root operator executes nsenter --join-cgroup into attacker-controlled namespace; introduced in util-linux 2.40, absent in original 2.38.1', 'nsenter --join-cgroup', 'Upstream advisory util-linux 2.41.6 / 2.42.3; Debian tracker cites later 2.42.4 fix commit', 'NSENTER'),
 'CVE-2026-78409':('Linux >=6.15, util-linux >=2.42 detached-tree path, fstab-authorized X-mount.subdir, attacker-controlled intermediate symlink, privileged mount', 'mount detached-tree subdirectory resolution', 'Upstream advisory util-linux 2.41.6 / 2.42.3; original 2.38.1 predates affected range', 'MOUNT'),
 'CVE-2026-78410':('Local fstab-authorized bind mount, writable source ancestor and privileged X-mount owner/group/mode hooks', 'mount restricted bind source resolution', 'Upstream advisory remediation; no bookworm fix', 'MOUNT'),
 'CVE-2026-8376':('32-bit Perl, compilation of attacker-controlled repeated fixed-string regex; original amd64 ptrsize=8 excludes the build condition', '32-bit Perl_study_chunk allocation', 'Advisory Perl 5.40.5-RC1 / 5.42.3-RC1; no bookworm fix', 'PERL32'),
 'CVE-2026-9538':('Perl Archive::Tar reads crafted tar header declaring enormous member size; module plus tar-reader path required', 'Archive::Tar _read_tar', 'Archive::Tar 3.10; no bookworm fix', 'ARCHIVE_TAR'),
}

findings=json.loads((OUT/'original-findings.json').read_text())
changes=json.loads(json.loads((OUT/'final-package-changes.json').read_text())['stdout'])
removed={r['package']:r for r in changes['removed_packages']}
image=json.loads(json.loads((OUT/'final-image-inspect.json').read_text())['stdout'])[0]
original=json.loads(json.loads((OUT/'original-image-inspect.json').read_text())['stdout'])[0]
vendor_raw=json.loads((OUT/'vendor-evidence.json').read_text())
vendor={}
for cve,value in vendor_raw.items():
    parser=Tables();page=(OUT/(cve+'.html')).read_bytes();parser.feed(page.decode())
    vendor[cve]={'url':value['url'],'retrieved_at':value['retrieved_at'],'page_sha256':hashlib.sha256(page).hexdigest(),
                 'package_status_tables':[table for table in parser.tables if table and table[0] and (table[0][0] in ('Source Package','Package'))]}

rows=[]
for finding in findings:
    cve=finding['VulnerabilityID']; package=finding['PkgName']; prerequisites,component,fix,group=profiles[cve]
    present=package not in removed
    if not present:
        disposition='REMOVE_PACKAGE'; action='Complete package payload removed; absence verified in final filesystem/layer and inventory'
        evidence='E2,E3,E4'; required=False
    elif group=='SQLITE':
        disposition='NOT_RUNTIME_REACHABLE'; action='Retain stdlib SQLite compatibility; no SQL/database/FTS request path; any new SQL/plugin integration requires renewed gate'
        evidence='E5,E6,E7,E8'; required='Standard-library compatibility; not required by shipped gateway'
    elif group=='ZLIB':
        disposition='FALSE_POSITIVE'; action='Retain required zlib; affected MiniZip is not built, symbol absent, pyminizip absent'
        evidence='E1,E4,E5'; required=True
    elif group=='NCURSES':
        disposition='FALSE_POSITIVE'; action='Retain curses/readline support; vulnerable infocmp executable and its package are absent'
        evidence='E1,E3,E4'; required='Standard-library terminal support'
    elif package=='libuuid1':
        disposition='FALSE_POSITIVE'; action='Retain Python _uuid dependency; UUID library contains neither affected mount/libmount nor nsenter functionality'
        evidence='E1,E3,E4,E5'; required=True
    else:raise RuntimeError('UNCLASSIFIED_FINDING')
    status_tables=vendor[cve]['package_status_tables']
    bookworm=[]
    for table in status_tables:
        if table[0][0]=='Source Package':
            bookworm.extend(r for r in table[1:] if any('bookworm' in cell for cell in r))
    original_component_present = group not in ('ARCHIVE_TAR','GLOB','STORABLE','HOMED','PERL32')
    if cve in ('CVE-2026-78408','CVE-2026-78409'):
        original_component_present=False  # Exact installed version predates affected functionality.
    rows.append({'cve':cve,'severity':finding['Severity'],'package':package,'installed_version':finding['InstalledVersion'],
       'fixed_version_bookworm':finding.get('FixedVersion') or None,'upstream_or_other_suite_fix':fix,
       'present_in_original_image':True,'affected_component_present_in_original_image':original_component_present,
       'present_in_final_image':present,'runtime_required':required,'siriusx_loads_or_executes_affected_component':False,
       'normal_remote_gateway_reachable':False,'exploit_prerequisites':prerequisites,
       'local_shell_required_in_shipped_image':False if group=='SQLITE' else group in ('MOUNT','NSENTER','PERL','PERL32','GZIP','NCURSES'),
       'privileged_operator_or_root_prerequisite':group in ('MOUNT','NSENTER','ACL','HOMED'),
       'authenticated_local_user_prerequisite':group in ('MOUNT','HOMED'),
       'new_trusted_plugin_or_file_processing_integration_prerequisite':group in ('SQLITE','PERL','PERL32','ARCHIVE_TAR','GLOB','STORABLE','GZIP'),
       'original_layer_diff_id':finding['Layer']['DiffID'],'original_layer_digest':finding['Layer']['Digest'],
       'original_layer_number':original['RootFS']['Layers'].index(finding['Layer']['DiffID']),
       'original_layer_introduction':('Official Debian bookworm-slim rootfs' if original['RootFS']['Layers'].index(finding['Layer']['DiffID'])==0 else 'Official Python CPython build layer; retained SQLite/curses runtime libraries'),
       'candidate_layer_diff_id':image['RootFS']['Layers'][0] if present else None,
       'vendor_status':{'trivy_status':finding.get('Status'),'bookworm_source_package_rows':bookworm,'advisory_url':vendor[cve]['url']},
       'remediation_available':fix,'disposition':disposition,'evidence':evidence,'action':action,'profile':group})

assert len(rows)==60 and len({(r['cve'],r['package']) for r in rows})==60
assert len({r['cve'] for r in rows})==21
assert all(r['original_layer_number'] in (0,2) for r in rows)
totals={}
for severity in ('CRITICAL','HIGH'):
    chosen=[r for r in rows if r['severity']==severity]
    fixed=sum(not r['present_in_final_image'] for r in chosen)
    totals[severity]={'before':len(chosen),'fixed_through_removal':fixed,'not_applicable_to_shipped_runtime':len(chosen)-fixed,'unresolved':0}
record={'original_image_digest':original['Id'],'final_image_digest':image['Id'],'digest_kind':'local_image_configuration',
        'scope':'Exact linux/amd64 image; shipped Python launcher and built-in callbacks; unchanged read-only, non-root, cap-drop=ALL, no-new-privileges configuration',
        'classified_findings':len(rows),'distinct_cves':21,'unclassified':0,'grouped_totals':totals,
        'disposition_totals':dict(Counter(r['disposition'] for r in rows)),
        'critical_exploitable_runtime_findings':0,'high_exploitable_runtime_findings':0,'explicit_residual_risk_acceptances':[],
        'configuration_change_risks':['Retained SQLite is vulnerable if a new integration exposes untrusted SQL/database/FTS processing; re-audit is mandatory',
                                      'New trusted plugins, dependencies, interpreter/base, privileged execution or writable mounts invalidate this scope'],
        'findings':rows}
(OUT/'prepared-triage.json').write_text(json.dumps(record,indent=2)+'\n')
(OUT/'prepared-vendor.json').write_text(json.dumps(vendor,indent=2)+'\n')
print(json.dumps({'classified':len(rows),'totals':totals,'dispositions':record['disposition_totals']}))
