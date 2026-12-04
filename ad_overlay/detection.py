"""Bounded yellow-bar search and white-Ad glyph matching at calibrated positions."""
from PIL import Image, ImageChops, ImageStat


class TextLabel:
    """Match one binary glyph mask at each configured position."""
    def __init__(self, config):
        self.config = config
        self.box = tuple(config['box'])
        width, height = self.box[2]-self.box[0], self.box[3]-self.box[1]
        rows = config['mask']
        if len(rows) != height or any(len(row) != width for row in rows):
            raise ValueError('Label mask dimensions do not match its box')
        self.mask = Image.new('L', (width, height))
        self.mask.putdata([255 if bit == '1' else 0 for row in rows for bit in row])
        self.background = ImageChops.invert(self.mask)
        self.count = self.mask.histogram()[255]
        self.background_count = width*height-self.count
        if not self.count or not self.background_count:
            raise ValueError('Label mask needs foreground and background')
        self.neutral = [255 if n <= config.get('neutral_spread',60) else 0 for n in range(256)]

        radius = config.get('search_radius',1)
        offsets = [(0,0)] + [(dx,dy) for dy in range(-radius,radius+1) for dx in range(-radius,radius+1) if dx or dy]
        x1, y1, x2, y2 = self.box
        self.search_boxes = [
            (x1 + x + dx, y1 + y + dy, x2 + x + dx, y2 + y + dy)
            for x, y in [(0, 0), *config.get('alternate_offsets', [])]
            for dx, dy in offsets
        ]

    def matches(self, image):
        for box in self.search_boxes:
            crop = image.crop(box).convert('RGB')
            luminance = crop.convert('L')
            foreground = ImageStat.Stat(luminance, self.mask).mean[0]
            background = ImageStat.Stat(luminance, self.background).mean[0]
            if foreground-background < self.config.get('min_contrast',45):
                continue
            r,g,b = crop.split()
            low = ImageChops.darker(ImageChops.darker(r,g),b)
            high = ImageChops.lighter(ImageChops.lighter(r,g),b)
            # Translucent badges may be brighter than the old fixed white cutoff.
            # Derive a cutoff between the expected letters and local background.
            foreground_low = ImageStat.Stat(low, self.mask).mean[0]
            background_low = ImageStat.Stat(low, self.background).mean[0]
            cutoff = max(self.config.get('white_min',145), background_low + .65*(foreground_low-background_low))
            bright = [255 if n >= cutoff else 0 for n in range(256)]
            white = ImageChops.multiply(low.point(bright),ImageChops.subtract(high,low).point(self.neutral))
            hit = ImageChops.multiply(white,self.mask).histogram()[255]
            if hit/self.count < self.config.get('min_recall',.85):
                continue
            extra = ImageChops.subtract(white,self.mask).histogram()[255]
            if extra/self.count <= self.config.get('max_extra_ratio',.30):
                return True
        return False


class PixelDetector:
    def __init__(self, profile):
        self.profile = profile
        self.positive = self.negative = 0
        self.state = 'unknown'
        self.presentation = 'panel'
        self.candidate = None
        self.candidate_count = 0
        self.labels = [TextLabel(c) for c in profile.get('text_labels',[])]
        width, height = profile['dimensions']
        self.points = [(round(p['point'][0]*(width-1)), round(p['point'][1]*(height-1)), p)
                       for p in profile['patches']]
        self.yellow_offsets = [0]
        search = profile.get('yellow_search')
        if search is not None:
            low, high = search['min_x'], search['max_x']
            if (type(low) is not int or type(high) is not int
                    or not 1 <= low <= high < width-1 or not self.points
                    or not profile.get('yellow_guard')):
                raise ValueError('Yellow search needs bounded integer centers and an edge guard')
            anchor = self.points[0][0]
            # Try the original calibration first; search only the small badge lane.
            centers = ([anchor] if low <= anchor <= high else [])
            centers += [x for x in range(low,high+1) if x != anchor]
            self.yellow_offsets = [x-anchor for x in centers]

    def yellow_at(self, image, offset, pixels, luminance):
        guard = self.profile.get('yellow_guard')
        for x,y,patch in self.points:
            x += offset
            if not 1 <= x < image.width-1 or not 1 <= y < image.height-1:
                return False
            misses = 0
            for xx in range(x-1,x+2):
                for yy in range(y-1,y+2):
                    if not all(lo <= c <= hi for c,lo,hi in zip(pixels[xx,yy][:3],patch['low'],patch['high'])):
                        misses += 1
                        if misses > 1:  # At least 8 of 9 pixels must pass 80%.
                            return False
            # Every sampled height must share one horizontal shift and dark edge.
            if guard:
                left = x+guard['right_offset']
                right_edge = left+guard['width']
                if not 0 <= left < right_edge <= image.width:
                    return False
                right = [luminance[xx,yy] for xx in range(left,right_edge) for yy in range(y-1,y+2)]
                if sum(value <= guard['max_luminance'] for value in right)/len(right) < guard['min_dark_fraction']:
                    return False
                bar = sum(luminance[xx,yy] for xx in range(x-1,x+2) for yy in range(y-1,y+2))/9
                if bar-sum(right)/len(right) < guard['min_contrast']:
                    return False
        return bool(self.points)

    def sample(self, image):
        p = self.profile
        if image.size != tuple(p['dimensions']):
            self.positive = self.negative = 0
            self.state = 'unknown'
            self.candidate = None
            self.candidate_count = 0
            return self.state
        pixels = image.load()
        luminance = (image.crop((0,0,image.width,max(y for _,y,_ in self.points)+2)).convert('L').load()
                     if self.points and p.get('yellow_guard') else None)
        yellow = any(self.yellow_at(image, offset, pixels, luminance) for offset in self.yellow_offsets)
        text = any(label.matches(image) for label in self.labels) if not yellow else False
        cue = 'fullscreen' if yellow else ('panel' if text else None)
        self.candidate_count = self.candidate_count + 1 if cue == self.candidate else 1
        self.candidate = cue
        if cue and self.candidate_count >= 3:
            self.presentation = cue
        positive = yellow or text
        self.positive = self.positive + 1 if positive else 0
        self.negative = 0 if positive else self.negative + 1
        if self.positive >= 3:
            self.state = 'ad'
        if self.negative >= 2:
            self.state = 'clear'
        return self.state
