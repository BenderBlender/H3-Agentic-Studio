from picture import *
from PIL import Image,ImageFont,ImageDraw
def chart():
    # Extract actual decoded, matched 1:1 fragments. Use the same display size, no detail filters.
    targets=[(249,464,148,'Паучок'),(886,262,216,'Фасад'),(1159,430,213,'Гараж'),(1287,235,92,'Реакция сына'),(1310,416,153,'Крик мамки'),(1519,483,213,'Семейный портрет')]
    def for_movie(mov):
        cuts=read_yuv(mov,[x[0] for x in targets])
        return [bgr(b''.join(z.tobytes() for z in cuts[i]))[y:y+292,x:x+590] for i,x,y,name in targets]
    a=for_movie(base);b=for_movie(dst/'FromTheDeep_032.mp4')
    result=Image.new('RGB',(1216,68+len(targets)*340+16),'#102326')
    pen=ImageDraw.Draw(result)
    reg=ImageFont.truetype('segoeui.ttf',22);bold=ImageFont.truetype('segoeuib.ttf',26)
    pen.text((12,14),'03.1   /   До',font=bold,fill='#ebeee7')
    pen.text((614,14),'03.2   /   После',font=bold,fill='#ffcf75')
    for j,(left,right,info) in enumerate(zip(a,b,targets)):
        yy=60+340*j
        pen.text((12,yy),tc(info[0])+'     '+info[3],font=reg,fill='#b9d6c9')
        for x,yuv in zip((12,614),(left,right)):result.paste(Image.fromarray(yuv[:,:,::-1]),(x,yy+36))
    result.save(rev/'Before_After.png')
if __name__=='__main__':chart()