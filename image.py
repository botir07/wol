from PIL import Image, ImageDraw

img = Image.new('RGB', (256, 256), color='#0a0612')
d = ImageDraw.Draw(img)
d.ellipse((48, 48, 208, 208), fill='#a855f7')
d.ellipse((88, 88, 168, 168), fill='#0a0612')
d.ellipse((108, 108, 148, 148), fill='#22d3ee')
img.save('icon.ico', format='ICO', sizes=[(256, 256)])
print("icon.ico created")
