// Executed on a temporary copy by text_repair.py. All I/O stays in that folder.
(function (cfg) {
    var prev = app.userInteractionLevel, coords = app.coordinateSystem;
    var base = File($.fileName).parent.fsName + "/";
    var output = File(base + "result.txt"), doc = null;
    function log(line) { output.writeln(line); }
    function safeOpen(name) {
        var f = File(base + name), n = app.documents.length;
        if (!f.exists) throw Error("Missing input");
        for (var i=0; i<n; i++) {
            var path = "";
            try { path = app.documents[i].fullName.fsName; } catch (_) {}
            if (path == f.fsName) throw Error("Temporary file already open");
        }
        var d = app.open(f);
        if (app.documents.length != n+1 || d.fullName.fsName != f.fsName)
            throw Error("Unexpected Illustrator document");
        doc = d;
        if (doc.artboards.length != 1) throw Error("Expected a single artboard");
    }
    function closeTemp() {
        if (doc) { doc.close(SaveOptions.DONOTSAVECHANGES); doc = null; }
    }
    function paths(item, list) {
        if (item.typename == "PathItem") { list.push(item); return; }
        var children = item.typename == "CompoundPathItem" ? item.pathItems : item.pageItems;
        for (var i=0; i<children.length; i++) paths(children[i], list);
    }
    // Curves are compared using both control handles, not just their bounds.
    function geometry(item) {
        var list=[], lines=[];
        paths(item,list);
        for (var i=0; i<list.length; i++) {
            var pts=list[i].pathPoints, row=[];
            for (var j=0; j<pts.length; j++) {
                var p=pts[j];
                row.push(p.anchor,p.leftDirection,p.rightDirection);
            }
            lines.push(row.join(","));
        }
        return lines.join(";");
    }
    function colorKey(c) {
        if (c.typename=="RGBColor") return "r"+[c.red,c.green,c.blue].join(",");
        if (c.typename=="CMYKColor") return "c"+[c.cyan,c.magenta,c.yellow,c.black].join(",");
        if (c.typename=="GrayColor") return "g"+c.gray;
        return "";
    }
    function eligible(item) {
        if (!item.editable || item.hidden || item.opacity!=100 || item.blendingMode!=BlendModes.NORMAL) return false;
        var b=item.geometricBounds, w=b[2]-b[0], h=b[1]-b[3];
        if (h<1 || w<h*0.6) return false;
        if (item.typename=="GroupItem") {
            if (item.clipped || item.pageItems.length<2 || item.pageItems.length>256) return false;
            for(var k=0;k<item.pageItems.length;k++){
                var ch=item.pageItems[k];
                if (ch.typename!="CompoundPathItem" && ch.typename!="PathItem") return false;
                if (!ch.editable || ch.hidden || ch.opacity!=100 || ch.blendingMode!=BlendModes.NORMAL) return false;
            }
        }
        var list=[]; paths(item,list);
        if (list.length<2 || list.length>512) return false;
        var key=colorKey(list[0].fillColor), n=0;
        if (!key) return false;
        for (var i=0;i<list.length;i++) {
            var p=list[i];
            n+=p.pathPoints.length;
            if (p.stroked || !p.filled || p.clipping || !p.closed || p.guides ||
                colorKey(p.fillColor)!=key || n>10000) return false;
        }
        return true;
    }
    function setType(t, s, font, size) {
        t.contents=s;
        var a=t.textRange.characterAttributes;
        a.textFont=font; a.size=size; a.tracking=0;
        a.horizontalScale=100; a.verticalScale=100;
        a.baselineShift=0; a.ligature=false; a.strokeColor=new NoColor();
        a.kerningMethod=AutoKernType.NOAUTOKERN;
    }
    function collect() {
        var seen=[], count=0, groups=doc.groupItems, compound=doc.compoundPathItems;
        var i, item;
        function add(obj,key) {
            count++;
            var b=obj.geometricBounds, a=doc.artboards[0].artboardRect;
            log(["O",key,b[0]-a[0],a[1]-b[1],geometry(obj)].join("\t"));
        }
        for(i=0;i<groups.length;i++) {
            item=groups[i];
            if (eligible(item)) {add(item,"G"+i);seen.push(item);}
        }
        for(i=0;i<compound.length;i++) {
            item=compound[i];
            var nested=false;
            for(var j=0;j<seen.length;j++) if(item.parent==seen[j]) { nested=true; break; }
            if (!nested && eligible(item)) add(item,"C"+i);
        }
        return count;
    }
    function scan() {
        if(!collect()) return;
        var layer=doc.layers.add(), t=doc.textFrames.pointText([100,200]);
        for (var i=0;i<cfg.fonts.length;i++) {
            var font;
            try { font=app.textFonts.getByName(cfg.fonts[i]); }
            catch (_) { log("Missing\t"+cfg.fonts[i]); continue; }
            // Frame width includes ink overhangs (e.g. f and r). Measure
            // the following zero's position to get the real advance.
            setType(t,"0",font,64);
            var zero=t.duplicate().createOutline(), origin=zero.geometricBounds[0];
            zero.remove();
            function sample(tag, id, s, size) {
                var g=null;
                try {
                    setType(t,tag=="L" ? s+"0" : s,font,size);
                    var width=0, data="";
                    g=t.duplicate().createOutline();
                    if(tag=="L") {
                        width=g.pageItems[0].geometricBounds[0]-origin;
                        if(s!=" ") {
                            if(g.pageItems.length!=2) return;
                            data=geometry(g.pageItems[1]);
                        }
                    } else data=geometry(g);
                    log([tag,i,id,width,data].join("\t"));
                } finally { if(g)g.remove(); }
            }
            for (var j=0;j<cfg.letters.length;j++) {
                var ch=cfg.letters.charAt(j);
                try { sample("L",j,ch,64); } catch (_) {}
            }
            for (j=0;j<cfg.refs.length;j++) {
                var ref=cfg.refs[j];
                if (ref.font==font.name) {
                    try { sample("R",j,ref.text,ref.size); } catch (_) {}
                }
            }
        }
        t.remove(); layer.remove();
    }
    function find(key) {
        var n=parseInt(key.substring(1),10);
        return key.charAt(0)=="G" ? doc.groupItems[n] : doc.compoundPathItems[n];
    }
    function info(){
        log(["Info",doc.textFrames.length,doc.rasterItems.length,doc.placedItems.length].join("\t"));
    }
    function apply() {
        var old=[],i, n=doc.textFrames.length;
        for(i=0;i<cfg.jobs.length;i++) {
            var item=find(cfg.jobs[i].key);
            if(!eligible(item)) throw Error("Outline changed");
            old.push(item);
            log(["Before",cfg.jobs[i].key,geometry(item)].join("\t"));
        }
        for(i=0;i<cfg.jobs.length;i++) {
            var job=cfg.jobs[i], target=old[i], list=[];
            var b=target.geometricBounds, t=doc.textFrames.pointText([b[0],b[3]]);
            paths(target,list);
            setType(t,job.text,app.textFonts.getByName(job.font),job.size);
            t.textRange.characterAttributes.fillColor=list[0].fillColor;
            var outline=t.duplicate().createOutline(), m=outline.geometricBounds;
            outline.remove();
            t.translate(b[0]-m[0], b[3]-m[3]);
            t.move(target,ElementPlacement.PLACEBEFORE);
            t.name=cfg.marker+job.key;
            target.remove();
        }
        if(doc.textFrames.length!=n+cfg.jobs.length) throw Error("Frame count changed");
        doc.selection=null;
        var ai=new IllustratorSaveOptions();
        ai.pdfCompatible=true; ai.compressed=true; ai.embedICCProfile=true;
        doc.saveAs(File(base+"editable.ai"),ai);
        var pdf=new PDFSaveOptions();
        pdf.preserveEditability=true; pdf.viewAfterSaving=false;
        pdf.colorDownsampling=0; pdf.grayscaleDownsampling=0; pdf.monochromeDownsampling=0;
        pdf.colorCompression=CompressionQuality.ZIP8BIT; pdf.grayscaleCompression=CompressionQuality.ZIP8BIT;
        doc.saveAs(File(base+"editable.pdf"),pdf);
        closeTemp();
        for (var k=0; k<2; k++) {
            safeOpen(k ? "editable.pdf" : "editable.ai");
            info();
            for (i=0;i<cfg.jobs.length;i++) {
                job=cfg.jobs[i];
                var text=doc.textFrames.getByName(cfg.marker+job.key);
                if (!text.editable || text.contents!=job.text || text.textRange.characterAttributes.textFont.name!=job.font)
                    throw Error("Text verification failed: "+job.key);
                var g=text.duplicate().createOutline();
                log([k ? "PDF" : "AI",job.key,geometry(g)].join("\t"));
                g.remove();
            }
            closeTemp();
        }
    }
    output.encoding="UTF-8"; output.lineFeed="Unix";
    if(!output.open("w"))throw Error("Cannot write result");
    try {
        app.userInteractionLevel=UserInteractionLevel.DONTDISPLAYALERTS;
        app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        safeOpen(cfg.input);
        info();
        if(doc.placedItems.length) throw Error("Embed linked artwork first");
        if(cfg.jobs) apply(); else scan();
        log("OK");
    } catch(e) { log("Error: "+e+" (line "+e.line+")"); }
    finally {
        try{closeTemp();} finally {
            app.userInteractionLevel=prev; app.coordinateSystem=coords; output.close();
        }
    }
})(settings);
