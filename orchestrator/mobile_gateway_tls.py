"""Opt-in private Wi-Fi HTTPS transport for the isolated HQ companion.

Staged only. No listener starts without an owner typing an exact confirmation.
No public/NAT, tunnel, auto-start, or changes to original HQ.
"""
from pathlib import Path
import argparse,ipaddress,os,re,ssl,stat,subprocess,tempfile,threading
from http.server import ThreadingHTTPServer
from mobile_gateway import ROOT,CONFIG,PORT,Handler,load_config,safe_status
TLS=ROOT/".mobile-tls"
OPENSSL="/usr/bin/openssl"
def wifi_ip():
    output=subprocess.check_output(["/usr/sbin/networksetup","-listallhardwareports"],text=True,timeout=5)
    match=re.search(r"Hardware Port: (?:Wi-Fi|AirPort)\s*\nDevice: (en\d+)\b",output)
    if not match:raise RuntimeError("Could not identify the Mac Wi-Fi interface.")
    device=match.group(1)
    text=subprocess.check_output(["/usr/sbin/ipconfig","getifaddr",device],text=True,timeout=5).strip()
    ip=ipaddress.IPv4Address(text)
    if not any(ip in ipaddress.IPv4Network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise RuntimeError("Wi-Fi must have a private RFC1918 IPv4 address.")
    return str(ip),device
def wifi_network(ip,device):
    output=subprocess.check_output(["/sbin/ifconfig",device],text=True,timeout=5)
    match=re.search(r"\binet "+re.escape(ip)+r" netmask (0x[0-9a-fA-F]+)\b",output)
    if not match:raise RuntimeError("Could not verify Wi-Fi subnet.")
    mask=str(ipaddress.IPv4Address(int(match.group(1),16)))
    network=ipaddress.IPv4Network(ip+"/"+mask,strict=False)
    if not any(network.subnet_of(ipaddress.IPv4Network(n)) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise RuntimeError("Wi-Fi subnet is not strictly private.")
    return network
def run(args,data=None):
    result=subprocess.run([OPENSSL]+args,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30)
    return result.stdout
def create_tls(directory,ip):
    # All CA private-key bytes stay in process memory/stdin, never in a file.
    directory=Path(directory);directory.mkdir(mode=0o700)
    ca=directory/"owner-ca.crt"; leaf=directory/"server.crt"; key=directory/"server.key"
    os.umask(0o077)
    ipaddress.IPv4Address(ip)
    with tempfile.TemporaryDirectory(prefix="hq-tls-signing-") as tmp:
        cfg=Path(tmp)/"extensions.cnf"
        cfg.write_text("[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=Apple Enterprises HQ local CA\n[ca]\nbasicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n[leaf]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nauthorityKeyIdentifier=keyid,issuer\nsubjectKeyIdentifier=hash\nsubjectAltName=IP:"+ip+"\n")
        ca_key=run(["genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048"])
        run(["req","-new","-x509","-key","/dev/stdin","-sha256","-days","14","-config",str(cfg),"-extensions","ca","-out",str(ca)],ca_key)
        run(["genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(key)])
        csr=Path(tmp)/"server.csr"
        run(["req","-new","-key",str(key),"-subj","/CN=Apple Enterprises HQ local","-out",str(csr)])
        run(["x509","-req","-in",str(csr),"-CA",str(ca),"-CAkey","/dev/stdin","-set_serial","0x"+os.urandom(16).hex(),"-sha256","-days","7","-extfile",str(cfg),"-extensions","leaf","-out",str(leaf)],ca_key)
        del ca_key
        run(["verify","-CAfile",str(ca),str(leaf)])
        cert_der=run(["x509","-in",str(ca),"-outform","DER"])
        (directory/"owner-ca.cer").write_bytes(cert_der)
        (directory/"ip.txt").write_text(ip+"\n")
    key.chmod(0o600)
def validate_tls(directory,ip):
    directory=Path(directory);key=directory/"server.key";leaf=directory/"server.crt";ca=directory/"owner-ca.crt"
    if directory.is_symlink() or stat.S_IMODE(directory.stat().st_mode)!=0o700:raise RuntimeError("TLS directory must be private 0700.")
    for f in (key,leaf,ca):
        d=f.stat()
        if f.is_symlink() or not stat.S_ISREG(d.st_mode) or d.st_uid!=os.getuid() or stat.S_IMODE(d.st_mode)!=0o600:raise RuntimeError("TLS files must be owner-only 0600.")
    if (directory/"ip.txt").read_text().strip()!=ip:raise RuntimeError("Wi-Fi IP changed. Existing certificate no longer matches; create a fresh owner-approved certificate.")
    run(["verify","-CAfile",str(ca),str(leaf)])
    # SAN checked via Python verified-client test when staged and trust at client handshake.
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.load_cert_chain(str(leaf),str(key))
    return ctx
class TLSMobileServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,ip,ctx,config=CONFIG,port=PORT,network=None):
        if network is None:
            if ip!="127.0.0.1":raise RuntimeError("Verified Wi-Fi subnet required.")
            network=ipaddress.IPv4Network("127.0.0.0/8")
        self.network=network
        self.pairing=load_config(config);self.sessions={};self.attempts=[];self.lock=threading.Lock();self.login_lock=threading.Lock();self.status_fn=safe_status;self.host_value=f"{ip}:{port}";self.origin="https://"+self.host_value
        super().__init__((ip,port),Handler,bind_and_activate=False)
        try:
            self.socket=ctx.wrap_socket(self.socket,server_side=True,do_handshake_on_connect=False)
            self.server_bind();self.server_activate()
        except Exception:self.server_close();raise
    def get_request(self):
        sock,addr=super().get_request();sock.settimeout(8)
        if ipaddress.IPv4Address(addr[0]) not in self.network:
            sock.close();raise OSError("Client outside approved private Wi-Fi subnet")
        try:sock.do_handshake()
        except Exception:sock.close();raise
        return sock,addr
if __name__=="__main__":
    parser=argparse.ArgumentParser();mode=parser.add_mutually_exclusive_group(required=True);mode.add_argument("--prepare",action="store_true");mode.add_argument("--serve",action="store_true");args=parser.parse_args()
    ip,device=wifi_ip()
    if args.prepare:
        create_tls(TLS,ip)
        print("Prepared public owner-ca.cer and private server key. No network listener started.")
        print("Review before transferring only the public certificate to iPhone. Never transfer server.key.")
    else:
        if input("Type ENABLE PRIVATE WIFI HTTPS after trusted CA installation and owner pairing: ")!="ENABLE PRIVATE WIFI HTTPS":raise SystemExit("No network change.")
        ctx=validate_tls(TLS,ip)
        server=TLSMobileServer(ip,ctx,network=wifi_network(ip,device))
        print("Private Wi-Fi HTTPS gateway: https://"+ip+":"+str(PORT)+"/login")
        try:server.serve_forever()
        finally:server.server_close()

