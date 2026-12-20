"""Run the real Windows transport in a private, temporary installation. No AI or TCP."""
import json
import os
import queue
import hashlib
import shutil
import subprocess as sp
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CS = ROOT/'desktop'
PREFIX = 'io.modelcontextprotocol/'
URI = 'fugavia://selection'
HOST = r'''
using System;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Security.AccessControl;
using System.Text;
using System.Threading.Tasks;
using System.Security.Principal;
namespace Fugavia {
static class Host {
    static string Previous;
    static int Calls;
    static Task<O> Read(McpProtocol peer,string name,O args){
        Calls++;
        return Task.FromResult(new O("data",new O("tool",name,"name","資料","version",4)));
    }
    static string[] Info(){
        using(var s=new FileStream(McpPipe.Address,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
        using(var r=new StreamReader(s))return r.ReadToEnd().Split('\n');
    }
    public static int Main(string[] args){
        if(args.Length==1&&args[0]=="named"){if(!McpPipe.SelectChannel("unit_a"))return 8;}
        else if(args.Length!=0)return McpPipe.Relay();
        var sid=WindowsIdentity.GetCurrent().User;
        var other=new SecurityIdentifier(WellKnownSidType.LocalServiceSid,null);
        if(McpPipe.Authenticate(sid,other,"a","a")||McpPipe.Authenticate(sid,sid,"a",null))return 2;
        while(true){
            using(var host=new McpPipe(Read)){
                var info=Info();string key=info[2];
                if(key.Length!=44||key==Previous) return 3;
                Previous=key;
                foreach(var proof in new[]{"",new string('?',key.Length)}){
                    using(var c=new System.IO.Pipes.NamedPipeClientStream(".",info[0],System.IO.Pipes.PipeDirection.InOut)){
                        c.Connect(3000);
                        var acl=c.GetAccessControl();
                        foreach(PipeAccessRule rule in acl.GetAccessRules(true,true,typeof(SecurityIdentifier)))
                            if(rule.AccessControlType==AccessControlType.Allow&&!sid.Equals(rule.IdentityReference))return 6;
                        var writer=new StreamWriter(c,new UTF8Encoding(false)){AutoFlush=true};
                        writer.WriteLine(proof);
                        try{if(c.ReadByte()!=-1)return 4;}catch(IOException){}
                    }
                }
                Console.WriteLine("ready");
                string command;
                while((command=Console.ReadLine())!=null&&command!="stop"){
                    if(command=="enable"){host.Listening=true;Console.WriteLine("on");}
                    if(command=="disable"){host.Listening=false;Console.WriteLine("off");}
                    if(command=="calls")Console.WriteLine(Calls);
                    if(command=="changed")host.Changed();
                    if(command=="drop")host.Disconnect();
                    if(command=="count")Console.WriteLine(host.Clients().Length);
                }
                if(command==null)return 0;
            }
            if(Directory.Exists(Path.GetDirectoryName(McpPipe.Address)))return 5;
            Console.WriteLine("stopped");
            if(Console.ReadLine()!="restart")return 0;
        }
    }
}
}'''


def packet(i, method, **args):
    return dict(jsonrpc='2.0', id=i, method=method, params=args)


HELLO = packet(1, 'initialize', protocolVersion='2025-11-25',
               clientInfo=dict(name='Fixture', version='1'), capabilities={})


class Process:
    def __init__(self, *cmd):
        self.child = sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL)
        self.output = queue.Queue()
        threading.Thread(target=self.lines, daemon=True).start()

    def lines(self):
        for line in self.child.stdout:
            self.output.put(line.decode('utf8').strip())
        self.output.put(None)

    def send(self, msg):
        if isinstance(msg, dict):
            msg = json.dumps(msg)
        self.child.stdin.write((msg+'\n').encode())
        self.child.stdin.flush()

    def receive(self):
        line = self.output.get(timeout=8)
        if line is None:
            raise AssertionError('Unexpected end of transport')
        return line

    def rpc(self, msg):
        self.send(msg)
        return json.loads(self.receive())

    def close(self):
        self.child.stdin.close()
        try:
            self.child.wait(timeout=3)
        except sp.TimeoutExpired:
            self.child.kill()
            self.child.wait()
        self.child.stdout.close()


@unittest.skipUnless(os.name == 'nt', 'Windows named pipes')
class PipeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path = Path(tmp.name)
        compiler = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        core = (CS/'Core.cs').read_text(encoding='utf-8-sig').split('sealed class Bridge:')[0]
        (path/'Data.cs').write_text('\n'.join(s for s in core.splitlines() if not s.startswith('using System.Windows'))+'\n}', encoding='utf8')
        (path/'Host.cs').write_text(HOST, encoding='utf8')
        (path/'spec').mkdir()
        (path/'spec/anchor.json').write_bytes((ROOT/'spec/anchor.json').read_bytes())
        shutil.copytree(ROOT/'spec/skills', path/'spec/skills')
        user = path/'support/skills/user-study'
        (user/'references').mkdir(parents=True)
        (user/'SKILL.md').write_text('---\nname: user-study\ndescription: Study\n---\nText.\n', encoding='utf8')
        (user/'references/grid.md').write_bytes(b'notes')
        invalid = user.parent/'bad'
        invalid.mkdir()
        (invalid/'SKILL.md').write_text('---\nname: bad\ndescription: Bad\n---\nText.\n', encoding='utf8')
        (invalid/'run.py').write_text('raise SystemExit', encoding='utf8')
        cls.server = path/'Host.exe'
        sp.run([compiler, '/nologo', '/codepage:65001', '/r:System.Web.Extensions.dll',
                'Host.cs', 'Data.cs', CS/'McpPipe.cs', CS/'McpProtocol.cs', CS/'McpSkills.cs', CS/'McpTools.cs', CS/'McpStudioTools.cs'], cwd=path, check=True)
        # Compile the actual winexe entry point. Do not run the user's installed copy.
        # Compile directly so testing does not depend on execution policy or a prebuilt application.
        fw = compiler.parent
        refs = ['System','System.Core','System.Runtime','System.Threading.Tasks','System.Runtime.WindowsRuntime',
                'System.Runtime.InteropServices.WindowsRuntime','System.Xaml','System.Drawing','System.Web.Extensions',
                'System.Xml','WPF/WindowsBase','WPF/PresentationCore','WPF/PresentationFramework']
        metadata = fw.parents[2]/'System32/WinMetadata'
        win = ['Foundation','Storage','Media','System','ApplicationModel','Devices']
        sp.run([compiler,'/nologo','/codepage:65001','/target:winexe','/platform:x64','/out:Fugavia.exe',
                *['/r:'+str(fw/(r+'.dll')) for r in refs],
                *['/r:'+str(metadata/('Windows.'+r+'.winmd')) for r in win], *CS.glob('*.cs')],
               cwd=path,check=True)
        cls.relay = path/'Fugavia.exe'

    def run_process(self, *cmd):
        proc = Process(*cmd)
        self.addCleanup(proc.close)
        return proc

    def connect(self, hello=HELLO):
        host = self.run_process(self.server)
        self.assertEqual(host.receive(), 'ready')
        relay = self.run_process(self.relay, '--mcp')
        relay.send(hello)
        self.assertIn('instructions', json.loads(relay.receive())['result'])
        host.send('enable')
        self.assertEqual(host.receive(), 'on')
        return host, relay

    def test_named_window_no_fallback(self):
        default, relay = self.connect()
        missing=self.run_process(self.relay,'--mcp','unit_b')
        missing.rpc(HELLO)
        self.assertTrue(missing.rpc(packet(2,'tools/call',name='get_project'))['result']['isError'])
        chosen=self.run_process(self.server,'named')
        self.assertEqual(chosen.receive(),'ready')
        chosen.send('enable')
        self.assertEqual(chosen.receive(),'on')
        second=self.run_process(self.relay,'--mcp','unit_a')
        second.rpc(HELLO)
        self.assertIn('structuredContent',second.rpc(packet(2,'tools/call',name='get_project'))['result'])
        default.send('calls')
        chosen.send('calls')
        self.assertEqual(default.receive(),'0')
        self.assertEqual(chosen.receive(),'1')
        chosen.send('stop')
        self.assertEqual(chosen.receive(),'stopped')
        self.assertIsNone(second.output.get(timeout=5))
        self.assertIn('structuredContent',relay.rpc(packet(3,'tools/call',name='get_project'))['result'])

    def test_offline_tool_message(self):
        relay = self.run_process(self.relay, '--mcp')
        relay.rpc(HELLO)
        result = relay.rpc(packet(2, 'tools/call', name='get_notes'))['result']
        self.assertTrue(result['isError'])
        self.assertIn('Fugavia を開いてください', result['content'][0]['text'])

    def test_discovery_while_disabled_never_reads_song(self):
        host = self.run_process(self.server)
        self.assertEqual(host.receive(), 'ready')
        relay = self.run_process(self.relay, '--mcp')
        self.assertIn('instructions',relay.rpc(HELLO)['result'])
        tools = relay.rpc(packet(2,'tools/list'))['result']['tools']
        for t in tools:
            result = relay.rpc(packet(3,'tools/call',name=t['name']))['result']
            self.assertTrue(result['isError'])
            self.assertIn('接続',result['content'][0]['text'])
        self.assertIn('error',relay.rpc(packet(4,'resources/read',uri=URI)))
        host.send('calls')
        self.assertEqual(host.receive(),'0')
        host.send('enable')
        self.assertEqual(host.receive(),'on')
        self.assertIn('structuredContent',relay.rpc(packet(5,'tools/call',name='get_project'))['result'])
        host.send('disable')
        self.assertEqual(host.receive(),'off')
        self.assertIsNone(relay.output.get(timeout=5))
        host.send('stop')
        self.assertEqual(host.receive(),'stopped')
        host.send('restart')
        self.assertEqual(host.receive(),'ready')
        other = self.run_process(self.relay,'--mcp')
        other.rpc(HELLO)
        self.assertTrue(other.rpc(packet(6,'tools/call',name='get_project'))['result']['isError'])

    def test_lifecycle_subscription_disconnect_cleanup(self):
        host, relay = self.connect()
        relay.send(dict(jsonrpc='2.0', method='notifications/initialized'))
        tools = relay.rpc(packet(2, 'tools/list'))['result']['tools']
        self.assertEqual({t['name'] for t in tools if t['annotations']['readOnlyHint']}, {'get_selection','get_project','get_analysis','get_notes',
                                                      'list_instruments','list_effects','measure','compare','inspect_attacks','compare_parts','list_skills','get_skill','get_lane_view',
                                                      'studio_state','search_techniques','get_clips','get_edit_history','match_timbre','measure_rebuild'})
        self.assertEqual(len(tools),62)
        for spec in tools:
            if spec['name'] in {'set_brief','set_title','track_options','track_action','edit_clip','edit_rack','quantize_notes','assign_instrument','select_track','set_scope','set_analysis_scope','listen_pattern','transport','audition_original','edit_history','cancel_process','preview_sound','keep_midi_take','refresh_sounds','create_sound','save_song','export_song','save_guide'}:
                self.assertIn('version',spec['inputSchema']['required'])
                self.assertFalse(spec['inputSchema']['additionalProperties'])
        view_tool = next(t for t in tools if t['name']=='set_lane_view')
        self.assertEqual(set(view_tool['inputSchema']['required']), {'mode','version'})
        self.assertEqual(view_tool['inputSchema']['properties']['mode']['enum'], ['both','wave','notes'])
        self.assertFalse(view_tool['annotations']['destructiveHint'])
        self.assertIn('error', relay.rpc(packet(3, 'tools/call', name='save')))
        self.assertIn('error', relay.rpc(packet(4, 'resources/read', uri='file:///hidden')))
        view = relay.rpc(packet(5, 'tools/call', name='get_selection'))['result']['structuredContent']
        res = relay.rpc(packet(6, 'resources/read', uri=URI))['result']['contents'][0]
        self.assertEqual(json.loads(res['text']), view)
        relay.rpc(packet(7, 'resources/subscribe', uri=URI))
        host.send('changed')
        self.assertEqual(json.loads(relay.receive())['method'], 'notifications/resources/updated')
        relay.rpc(packet(8, 'resources/unsubscribe', uri=URI))
        host.send('changed')
        with self.assertRaises(queue.Empty):
            relay.output.get(timeout=.2)
        host.send('drop')
        self.assertIsNone(relay.output.get(timeout=5))
        host.send('stop')
        self.assertEqual(host.receive(), 'stopped')
        host.send('restart')
        self.assertEqual(host.receive(), 'ready')
        host.send('stop')
        self.assertEqual(host.receive(), 'stopped')

    def test_anchor_exact_recital_per_peer_and_operation_allowlist(self):
        host, relay = self.connect()
        anchor = json.loads(relay.rpc(packet(4,'resources/read',uri='fugavia://anchor'))['result']['contents'][0]['text'])
        self.assertEqual(anchor['recite'],[anchor['goal'],*anchor['acceptance']])
        request = dict(version=anchor['version'],recite=anchor['recite'])
        names = {t['name'] for t in relay.rpc(packet(5,'tools/list'))['result']['tools'] if not t['annotations']['readOnlyHint']}
        self.assertEqual(names,{'confirm_anchor','edit_notes','apply_performance','undo_last','add_track','remove_track','set_track','set_device_param',
                               'add_effect','remove_effect','set_tempo','set_markers','new_project','play','stop','point_at','prepare_review','shape_resonance','subtract_stem','set_lane_view',
                               'set_brief','set_title','track_options','track_action','edit_clip','edit_rack','quantize_notes','assign_instrument','select_track','set_scope','set_analysis_scope','listen_pattern','transport','audition_original','edit_history','cancel_process','preview_sound','keep_midi_take','refresh_sounds','create_sound','save_song','export_song','save_guide'})
        for name in names-{'confirm_anchor'}:
            self.assertTrue(relay.rpc(packet(6,'tools/call',name=name))['result']['isError'])
        host.send('calls')
        self.assertEqual(host.receive(),'0')
        for bad in (dict(request,version='old'),dict(request,recite=anchor['recite'][1:]),dict(request,extra=1)):
            self.assertTrue(relay.rpc(packet(7,'tools/call',name='confirm_anchor',arguments=bad))['result']['isError'])
        self.assertTrue(relay.rpc(packet(8,'tools/call',name='confirm_anchor',arguments=request))['result']['structuredContent']['confirmed'])
        self.assertIn('structuredContent',relay.rpc(packet(9,'tools/call',name='add_track'))['result'])
        for name in ('run','script','read_file','save','import','open','delete_project','export','settings','register','mcp-original'):
            self.assertIn('error',relay.rpc(packet(10,'tools/call',name=name)))
        second = self.run_process(self.relay,'--mcp')
        second.rpc(HELLO)
        self.assertTrue(second.rpc(packet(11,'tools/call',name='add_track'))['result']['isError'])
        relay.rpc(packet(12,'tools/call',name='confirm_anchor',arguments={}))
        self.assertTrue(relay.rpc(packet(13,'tools/call',name='add_track'))['result']['isError'])

    def test_tool_instructions_delivered_over_mcp(self):
        if __package__:
            from .mcp_skill_contract_test import check_procedures
        else:
            from mcp_skill_contract_test import check_procedures

        _, relay = self.connect()
        relay.send(dict(jsonrpc='2.0', method='notifications/initialized'))

        def call(method, **args):
            return relay.rpc(packet(2, method, **args))['result']

        catalogue = call('tools/list')['tools']
        summaries = call('tools/call', name='list_skills')['structuredContent']['skills']
        built_in = {p.parent.name for p in (ROOT/'spec/skills').glob('*/SKILL.md')}
        received = {}
        for summary in summaries:
            name = summary['name']
            if name not in built_in:
                continue
            resp = call('tools/call', name='get_skill', arguments=dict(name=name))
            received[name] = '\n'.join(part['text'] for part in resp['content'])
        self.assertEqual(set(received), built_in)
        owners = check_procedures(self, catalogue, received)
        for skill in set(owners.values()) - {'fugavia-workflow'}:
            self.assertIn('`' + skill + '`', received['fugavia-workflow'], 'missing route to ' + skill)

    def test_skill_manifest_matches_prompts_tools_and_bytes(self):
        meta = {PREFIX+'protocolVersion':'2026-07-28', PREFIX+'clientInfo':HELLO['params']['clientInfo']}
        host, relay = self.connect(packet(1, 'server/discover', _meta=meta))
        def call(method, **args):
            return relay.rpc(packet(3, method, _meta=meta, **args))
        caps = call('server/discover')['result']['capabilities']
        self.assertIn(PREFIX+'skills', caps['extensions'])
        self.assertIn('prompts', caps)
        entries = call('skills/list')['result']['skills']
        prompts = call('prompts/list')['result']['prompts']
        tools = call('tools/call', name='list_skills')['result']['structuredContent']['skills']
        self.assertEqual({e['frontmatter']['name'] for e in entries},
                         {p.parent.name for p in (ROOT/'spec/skills').glob('*/SKILL.md')} | {'user-study'})
        self.assertEqual([s['name'] for s in tools], [p['name'] for p in prompts])
        for entry in entries:
            uri = entry['uri']
            name = entry['frontmatter']['name']
            self.assertNotEqual(name, 'bad')
            self.assertEqual(call('skills/get', uri=uri)['result']['skill'], entry)
            msgs = call('prompts/get', name=name)['result']['messages']
            result = call('tools/call', name='get_skill', arguments=dict(name=name))['result']
            self.assertEqual(result['structuredContent']['text'], result['content'][0]['text'])
            self.assertEqual(len(msgs), len(entry['resources']))
            for i, file in enumerate(entry['resources']):
                text = call('resources/read', uri=file['uri'])['result']['contents'][0]['text']
                raw = text.encode('utf8')
                self.assertEqual(file['size'], len(raw))
                self.assertEqual(file['digest'], 'sha256:'+hashlib.sha256(raw).hexdigest())
                self.assertEqual(text, msgs[i]['content']['text'])
                if i and name=='fugavia-instruments':
                    label = file['uri'].rsplit('/',1)[1]
                    self.assertIn(label, result['structuredContent']['files'])
                else:
                    self.assertEqual(text, result['content'][i]['text'])
                if i == 0 and name != 'user-study':
                    self.assertEqual(raw, (ROOT/'spec/skills'/name/'SKILL.md').read_bytes())
        self.assertTrue(call('tools/call', name='get_skill', arguments=dict(name='../x'))['result']['isError'])
        self.assertIn('error', call('prompts/get', name='user-study', arguments=dict(path='hidden')))
        self.assertIn('error', call('resources/read', uri='skill://user-study/../run.py'))
        self.assertIn('error', call('skills/get', uri='skill://user-study/references/grid.md'))
        self.assertTrue(call('tools/call', name='add_track')['result']['isError'])

    def test_skill_catalogue_targeted_reads(self):
        # Independent client, so testing all entries on both transports stays within 120 calls/min.
        host, relay = self.connect()
        name = 'fugavia-instruments'
        def get(**args):
            return relay.rpc(packet(3,'tools/call',name='get_skill',arguments=dict(name=name,**args)))['result']
        folder = ROOT/'spec/skills'/name/'references'
        index = get()
        self.assertEqual(set(index['structuredContent']['files']),{p.name for p in folder.iterdir()})
        self.assertEqual(index['content'][1]['text'].encode('utf8'),(folder/'pack.md').read_bytes())
        for path in folder.iterdir():
            asset = get(file=path.name)
            self.assertEqual(path.read_bytes(),asset['content'][0]['text'].encode('utf8'))
            self.assertEqual(f'skill://{name}/references/{path.name}',asset['structuredContent']['uri'])
        for unknown in ('../pack.md','references/pack.md','../other/palette-vln.md','unknown.md'):
            self.assertTrue(get(file=unknown)['isError'])

    def test_modern_subscription_and_rate_limit(self):
        meta = {PREFIX+'protocolVersion':'2026-07-28', PREFIX+'clientInfo':HELLO['params']['clientInfo']}
        host, relay = self.connect(packet(1, 'server/discover', _meta=meta))
        result = relay.rpc(packet(2, 'subscriptions/listen', _meta=meta, notifications=dict(resourceSubscriptions=[URI])))
        self.assertEqual(result['method'], 'notifications/subscriptions/acknowledged')
        host.send('changed')
        self.assertEqual(json.loads(relay.receive())['params']['_meta'][PREFIX+'subscriptionId'], 2)
        for i in range(3, 121):
            self.assertIn('result', relay.rpc(packet(i, 'ping', _meta=meta)))
        self.assertIn('error', relay.rpc(packet(121, 'ping', _meta=meta)))

    def test_modern_direct_request_is_static(self):
        host = self.run_process(self.server)
        self.assertEqual(host.receive(), 'ready')
        relay = self.run_process(self.relay, '--mcp')
        meta = {PREFIX+'protocolVersion':'2026-07-28', PREFIX+'clientInfo':HELLO['params']['clientInfo']}
        relay.send(packet(1, 'tools/list', _meta=meta))
        self.assertEqual(len(json.loads(relay.receive())['result']['tools']),62)
        meta[PREFIX+'protocolVersion']='2099-01-01'
        self.assertEqual(relay.rpc(packet(2,'ping',_meta=meta))['error']['code'],-32022)
