#!/usr/bin/env python3
"""Apply the generated shared shell to Quarto's self-contained manuscript.
Run after build.py and quarto render, before replacing the placeholder.
"""
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def wrap(shell, rendered):
    article = re.search(r'<main\b[^>]*id="quarto-document-content"[^>]*>([\s\S]*?)</main>', rendered)
    if not article:
        raise ValueError('Quarto document main region missing; refusing to publish a partial paper')
    if '<script id="ux-data"' not in shell or '<main id="main"' not in shell:
        raise ValueError('Build the shared site shell before wrapping the paper')
    content = article.group(1)
    content = re.sub(r'<p[^>]*><a href="../">← wemustactnow tracker</a></p>', '', content)
    content = re.sub(r'<table\b([\s\S]*?)</table>', r'<div class="table-scroll"><table\1</table></div>', content)
    # Promote manuscript sections beneath the single page title and provide jumps.
    headings = re.findall(r'<section id="([^"]+)" class="level1">\s*<h1>(.*?)</h1>', content)
    short_labels = {'II. From the Solow Paradox to the Productivity J-Curve': 'Productivity J-curve', 'III. Data and Coding of Studies': 'Data and methods', 'IV. Micro Evidence from Field Experiments': 'Task-level evidence', 'V. Macro Assessments and Growth Accounting': 'Economy-wide forecasts', 'VI. Reconciling Micro and Macro': 'Connecting the two scales', 'VII. Heterogeneity, Diffusion, and Measurement': 'Diffusion and measurement'}
    jumps = '<nav class="ux-jumps" aria-label="Paper sections">' + ''.join('<a href="#'+i+'">'+short_labels.get(label, label)+'</a>' for i,label in headings) + '</nav>'
    content = re.sub(r'(<section[^>]*class="level1"[^>]*>\s*)<h1>(.*?)</h1>', r'\1<h2>\2</h2>', content)
    content = re.sub(r'(<section[^>]*class="level2"[^>]*>\s*)<h2>(.*?)</h2>', r'\1<h3>\2</h3>', content)
    content = re.sub(r'<div class="abstract">\s*<div class="block-title">Abstract</div>([\s\S]*?)</div>', r'<details class="ux-details"><summary>Read the abstract</summary>\1</details>', content)
    content = content.replace('</header>', '</header>'+jumps, 1)
    # Keep the title and article, excluding Quarto navigation/chrome. Image assets
    # and footnotes are already embedded by embed-resources: true.
    content = '<p class="back"><a href="../research/">← Research</a></p>' + content
    return re.sub(r'(<main id="main"[^>]*>)[\s\S]*?(</main>)', lambda m:m[1]+content+m[2], shell, count=1)

def main():
    shell=ROOT/'_site/paper/index.html'; rendered=ROOT/'research/paper/paper.html'
    shell.write_text(wrap(shell.read_text(),rendered.read_text()),encoding='utf-8')

if __name__=='__main__':main()
