# Character references are scoped to each single-take prompt. Speaker IDs stay fixed.
roster={
'S01':["the father angel, a bald and stout man with a brown handlebar moustache, gold halo, white wings and robe","the stone under the cemetery oak with one corked jug and one closed blue globe at its foot"],
'S04':["Bubba, the stocky short-legged adult with black moustache, tan hat, striped red shirt, denim dungarees and stubby brown boots","the clear waterline, sandy floor and single tiny dark tadpole"],
'S05':["the owner's upright olive Godzilla with heavy brows, blunt square muzzle, broad hands, ochre belly and jagged slate-blue leaf-shaped back plates","the one small green wooden flat-bottomed skiff balanced on the crown"],
'S08':["the broad olive giant with heavy brows, short muzzle, yellow throat and cool blue-grey dorsal plates","the green flat-bottomed wooden skiff with a loose rope flying right"],
'S09':["the bareheaded olive giant with a broad muzzle in the right foreground","the single intact brown-spotted cow with a brass bell at left"],
'S10':["the bareheaded green Godzilla with large, luminous blue dorsal plates and ochre belly at screen right","the empty street, wooden shops on the left and intact red star water tower at the far right"],
'S11':["the contented seated olive Godzilla at right, broad feet forward and hands resting on the belly","the empty street with a blackened left row and red star water tower listing to the right"],
'S13':["Mama, a stout older woman with pink rollers, a red bow and lilac polka-dot nightdress on the right","Bubba, the short adult cowboy in tan hat, striped red shirt and blue overalls on the left","one black rotary telephone with a single connected handset on a wooden crate"],
'S14':["Mama, the stout woman with pink rollers and lilac polka dots at the right edge","the slender young adult son in a frayed straw hat, seen over his shoulder on the left","the closed, cross-braced wooden doors of a distant garage"],
'S16':["Mama, the stout older woman with pink rollers, red bow and lilac polka-dot nightdress on the right","the freckled son in his frayed straw hat, cream shirt and blue overalls at left"],
'S17':["Mama in pink rollers, red bow and lilac polka-dot nightdress on the right porch step","the thin son in straw hat and overalls on the left","the distant bareheaded seated Godzilla, olive hide, broad hands, ochre belly and jagged slate-blue dorsal plates"],
'S18':["the freckled young adult son on the left in a frayed straw hat, rolled cream shirt and blue denim overalls","the lean, older Uncle Earl on the right in a green cap and grey mechanic coveralls with stubble, pocket wrench and a matching long nose and black forelock"],
'S19':["the bald moustached father angel on a headstone, white wings and robe, thin gold halo","the closed blue school globe and small corked jug beside the same stone in a hillside cemetery"]
}
def labels(sid,sub):
    subjects=roster.get(sid,[sub])
    ids=['<Subject '+str(i+1)+'>' for i in range(len(subjects))]
    joined=', '.join(ids[:-1])+' and '+ids[-1] if len(ids)>1 else ids[0]
    defs='\n'.join(f'{lab} is {obj} in <Picture 1>.' for lab,obj in zip(ids,subjects))
    keeps='\n'.join(f'{lab} (appears in [Shot 1]): fully_preserved - keep the identity, colours and relative proportions of {obj}.' for lab,obj in zip(ids,subjects))
    return defs,keeps,joined
