"""Install pinned, locally packaged HLS and DASH players. Verifies npm SRI before extracting."""
from pathlib import Path
import json,hashlib,tarfile,base64,shutil
root=Path(__file__).resolve().parents[1]
cache=root/'.work/downloads'
target=root/'extension/players'
members={
    'hls.js':{'dist/hls.light.min.js':'hls.light.min.js','LICENSE':'hls-license.txt'},
    'dashjs':{'dist/modern/umd/dash.mediaplayer.min.js':'dash.mediaplayer.min.js',
              'LICENSE.md':'dash-license.md','dist/modern/umd/dash.mediaplayer.min.js.LICENSE.txt':'dash-notices.txt'}
}
def run():
    target.mkdir(exist_ok=True,parents=True)
    for name,ver,url,integrity in json.loads((root/'scripts/players.lock.json').read_text('utf8')):
        tarball=cache/(name+'-'+ver+'.tgz')
        if not tarball.exists():
            from transfer import transfer
            transfer(url,tarball)
        with tarball.open('rb') as src:
            if integrity!='sha512-'+base64.b64encode(hashlib.file_digest(src,'sha512').digest()).decode('ascii'):
                raise ValueError('Unexpected npm content '+name)
        with tarfile.open(tarball,'r:gz') as t:
            for key,dest in members[name].items():
                member=t.getmember('package/'+key)
                if not member.isfile():raise ValueError(key)
                with t.extractfile(member) as data,(target/dest).open('wb') as handle:shutil.copyfileobj(data,handle)
                if '.js' not in dest:shutil.copyfile(target/dest,root/'vendor/licenses'/dest)
                print(dest,(target/dest).stat().st_size)
if __name__=='__main__':run()
