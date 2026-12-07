"""Reproducible schematic of linear empirical and finite-mixture quantiles.

Supplied mixture parameters are illustrative, not fitted to Panel A samples.
No waveform simulation or statistical fitting is performed.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib import patheffects
from matplotlib.text import Text

from dual_tail_characterization.eye_height import mixture_probability, mixture_tail_quantile
from dual_tail_characterization.level_analysis import Components


def illustrative_mixture():
    """Shared supplied example parameters; not a fit to any waveform or panel A."""
    return Components([.65,.35],[.25,.50],[.06,.08])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,default=Path('drawings/quantile_methods'))
    args=parser.parse_args()
    output=args.output_dir
    output.mkdir(parents=True,exist_ok=True)

    observations=np.array([.10,.18,.25,.33,.42,.55])
    p=.90
    alpha=1-p
    probabilities=np.arange(len(observations))/(len(observations)-1)
    h=1+(len(observations)-1)*p
    lower_index=int(np.floor(h))-1
    fraction=h-np.floor(h)
    empirical=float(np.quantile(observations,p,method='linear'))
    mixture=illustrative_mixture()
    boundary=mixture_tail_quantile(mixture,alpha,upper=True)
    cdf=float(mixture_probability(mixture,boundary))
    sf=float(mixture_probability(mixture,boundary,survival=True))
    tolerance=1e-12
    assert abs(empirical-.485)<tolerance
    assert abs(sum(mixture.weights)-1)<tolerance
    assert abs(cdf-p)<tolerance and abs(sf-alpha)<tolerance

    with plt.rc_context({'font.family':'DejaVu Sans','font.size':11,
                         'axes.labelsize':12,'axes.titlesize':14,
                         'xtick.labelsize':11,'ytick.labelsize':11,'legend.fontsize':11,
                         'axes.spines.top':False,'axes.spines.right':False,
                         'figure.facecolor':'white','axes.facecolor':'white',
                         'svg.fonttype':'none','pdf.fonttype':42,
                         'mathtext.fontset':'stix'}):
        # Fixed portrait geometry shared by the raster and vector exports.
        # Header, panel gap and footer each have their own reserved space.
        fig=plt.figure(figsize=(7.5,10),dpi=600)
        layout=fig.add_gridspec(2,1,left=.135,right=.955,bottom=.205,top=.80,hspace=.58)
        left=fig.add_subplot(layout[0]);right=fig.add_subplot(layout[1])
        fig.suptitle('Schematic example:\nTwo upper-tail boundary methods',y=.98,fontsize=16,linespacing=1.15)
        fig.text(.5,.905,'Illustrative inputs; the methods need not\nproduce identical boundaries.',
                 ha='center',va='top',fontsize=11,linespacing=1.3)

        left.set_title('A  Empirical quantile',loc='left',pad=14,fontweight='bold')
        left.plot(observations,probabilities,color='black',lw=1.5,
                  label='Linear quantile interpolation')
        left.scatter(observations,probabilities,s=35,facecolors='white',edgecolors='black',zorder=4)
        left.scatter(observations[lower_index:lower_index+2],probabilities[lower_index:lower_index+2],
                     s=65,color='black',zorder=5)
        left.hlines(p,0,empirical,color='black',linestyle='--',lw=1)
        left.vlines(empirical,0,p,color='black',linestyle='--',lw=1)
        left.scatter([empirical],[p],marker='D',s=45,facecolors='white',edgecolors='black',zorder=6)
        left.text(.025,p-.065,r'$p=0.90$',fontsize=11)
        left.annotate('0.42',(.42,.80),xytext=(9,-15),textcoords='offset points',ha='left')
        left.annotate('0.55',(.55,1),xytext=(0,-20),textcoords='offset points',ha='center')
        left.text(.045,.66,'Boundary interpolated between\nadjacent sorted observations.',transform=left.transAxes,
                  va='top',fontsize=11,linespacing=1.2,clip_on=False,zorder=7)
        # Separate math-text artists avoid multiline glyph/baseline clipping.
        left.text(.045,.40,r'$h=5.5$',transform=left.transAxes,ha='left',va='top',fontsize=12,clip_on=False,zorder=7)
        left.text(.045,.24,r'$b_{-}=0.485$',transform=left.transAxes,ha='left',va='top',fontsize=12,clip_on=False,zorder=7)
        left.set(xlim=(0,.61),ylim=(-.015,1.06),xlabel='Coordinate (arbitrary units)',ylabel='Cumulative probability')
        left.legend(loc='upper left',bbox_to_anchor=(0,1.02),frameon=False,fontsize=11)

        grid=np.unique(np.r_[np.linspace(-.02,.85,2500),boundary])
        densities=np.array([w*np.exp(-.5*((grid-m)/s)**2)/(s*np.sqrt(2*np.pi))
                            for w,m,s in zip(mixture.weights,mixture.means,mixture.sigmas)])
        total=densities.sum(axis=0)
        right.set_title('B  Finite mixture quantile',loc='left',pad=14,fontweight='bold')
        for k,(density,style) in enumerate(zip(densities,['--',':']),1):
            right.plot(grid,density,color='black',ls=style,lw=1,label=f'Weighted component {k}')
        right.plot(grid,total,color='black',lw=2.2,label='Illustrative fitted mixture')
        right.fill_between(grid,0,total,where=grid>=boundary,color='0.85',edgecolor='0.6',hatch='///',linewidth=.3)
        right.vlines(boundary,0,2.0,color='black',linestyle='--',lw=1)
        right.annotate(r'Tail area $\alpha_{-}=0.10$',xy=(boundary+.055,.30),xytext=(.47,2.25),
                       fontsize=11,annotation_clip=False,zorder=7,arrowprops={'arrowstyle':'->','color':'black','lw':.9})
        right.text(.47,.60,rf'$b_{{-}}={boundary:.6f}$',transform=right.transAxes,ha='left',va='bottom',fontsize=12,clip_on=False,zorder=7)
        right.set(xlim=(0,.82),ylim=(0,5.4),xlabel='Coordinate (arbitrary units)',ylabel='Probability density')
        right.legend(loc='upper right',frameon=False,fontsize=11)

        fig.text(.135,.122,'Both panels show the upper-tail boundary of a lower-side population.',fontsize=11)
        fig.text(.135,.100,r'$p=1-\alpha_{-}=0.90$. Opposing lower-tail: cumulative probability $\alpha_{+}$.',fontsize=11)
        fig.text(.135,.078,'Density height is not tail probability. Panel B uses supplied parameters;',fontsize=11)
        fig.text(.135,.056,'it is not a fit to the six observations in Panel A.',fontsize=11)
        # Agg's high-DPI math bitmap can truncate subscripts/descenders on
        # this platform. Normal path effects render the same math-text glyph
        # outlines as paths, keeping separate Text artists and point sizes.
        for artist in fig.findobj(match=Text):
            if '$' in artist.get_text():
                artist.set_path_effects([patheffects.Normal()])
        description='Schematic example; Panel A illustrates NumPy linear quantile interpolation, not the empirical CDF. Panel B parameters are supplied, not fitted to Panel A.'
        # Render the high-resolution raster before switching to vector backends.
        fig.savefig(output/'quantile_methods.png',dpi=600,metadata={'Description':description})
        fig.savefig(output/'quantile_methods.svg',metadata={'Title':'Quantile methods schematic','Description':description})
        fig.savefig(output/'quantile_methods.pdf',metadata={'Title':'Quantile methods schematic','Subject':description})
        fig.savefig(output/'quantile_methods_preview.png',dpi=150)
        plt.close(fig)

    values=dict(schematic=True,coordinate_unit='arbitrary units',population_side='lower-side population; upper-tail boundary',
        target_cumulative_probability=p,target_upper_tail_probability=alpha,
        empirical=dict(observations=observations.tolist(),plotting_probabilities=probabilities.tolist(),
            quantile_convention='NumPy method=linear / Hyndman-Fan type 7',one_based_h=float(h),
            bracketing_observations=observations[lower_index:lower_index+2].tolist(),interpolation_fraction=float(fraction),
            boundary=empirical,connected_curve_label='Linear quantile interpolation',connected_curve_is_empirical_cdf=False),
        illustrative_mixture=dict(weights=list(mixture.weights),means=list(mixture.means),standard_deviations=list(mixture.sigmas),
            parameter_origin='supplied illustrative parameters; not fitted to Panel A observations',weight_sum=sum(mixture.weights),
            boundary=boundary,cdf_at_boundary=cdf,survival_at_boundary=sf,cdf_probability_residual=cdf-p,
            survival_probability_residual=sf-alpha,solver='project mixture_tail_quantile, direct upper-tail survival inversion'),
        opposing_boundary='lower-tail quantile at cumulative probability alpha_plus',verification_tolerance=tolerance,
        verification_passed=True,outputs=['quantile_methods.svg','quantile_methods.pdf','quantile_methods.png'],png_dpi=600)
    (output/'quantile_methods.json').write_text(json.dumps(values,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps(dict(output_dir=str(output.resolve()),empirical_boundary=empirical,mixture_boundary=boundary,cdf=cdf,survival=sf,verification_passed=True),indent=2))

if __name__=='__main__':
    main()
