#!/usr/bin/env python3
"""Port donor MT6358 gauge NVMEM, gated by exact A31 RTC layout."""
import argparse, hashlib, json, re, subprocess
from pathlib import Path
PINS = {'rtc-mt6397.c':'33be6263275382eb0f01fd68f3dd3006382d36c28fb7081f4254ebae69060ee3',
'donor/drivers/rtc/rtc-mt6397.c':'93bed32991f990e4c9e0b28fa3be3fcaaf0eb3975afe06d4d54581d2c15c2dad',
'donor/drivers/power/supply/mt6358-gauge.c':'169b748cf8a9d243a7994748ead830b22ca4e397c44ed3f4077b7fadb2a42056',
'stock/rtc-mt6358.c':'6b8f4f349e507b240f37305593decd352b115d3d66f2ce783a4094477bb4128c',
'native/rtc.h':'51566e8d7800589213659b062005554755ea9b0a967e3bed6dcd33abb3d28112'}
HELPERS = r'''
/* A31 MT6358 gauge cells: donor AL_HOU/AL_MTH upper bytes.
 * SPAR0 is shared with power-on alarm state: expose it read-only.
 */
static const unsigned int a31_rtc_spare_regs[] = { 0x1c, 0x22, 0x30 };

static int a31_rtc_nvram_read(void *priv, unsigned int offset, void *val,
                              size_t bytes)
{
	struct mt6397_rtc *rtc = priv;
	u8 *buf = val;
	unsigned int v;
	int ret = 0;

	if (offset > ARRAY_SIZE(a31_rtc_spare_regs) ||
	    bytes > ARRAY_SIZE(a31_rtc_spare_regs) - offset)
		return -EINVAL;
	mutex_lock(&rtc->lock);
	while (bytes--) {
		ret = regmap_read(rtc->regmap, rtc->addr_base +
				  a31_rtc_spare_regs[offset], &v);
		if (ret)
			break;
		*buf++ = (v >> (offset == 2 ? 0 : 8)) & 0xff;
		offset++;
	}
	mutex_unlock(&rtc->lock);
	return ret;
}

static int a31_rtc_nvram_write(void *priv, unsigned int offset, void *val,
                               size_t bytes)
{
	struct mt6397_rtc *rtc = priv;
	u8 *buf = val;
	int ret = 0;

	/* Validate whole request before touching hardware. No SPAR0 writes. */
	if (offset > ARRAY_SIZE(a31_rtc_spare_regs) ||
	    bytes > ARRAY_SIZE(a31_rtc_spare_regs) - offset)
		return -EINVAL;
	if (!bytes)
		return 0;
	/* Only single-byte gauge operations are supported. */
	if (offset >= 2 || bytes != 1)
		return -EOPNOTSUPP;
	mutex_lock(&rtc->lock);
	ret = regmap_update_bits(rtc->regmap, rtc->addr_base +
				 a31_rtc_spare_regs[offset], 0xff00,
				 (unsigned int)*buf << 8);
	if (!ret)
		ret = mtk_rtc_write_trigger(rtc);
	mutex_unlock(&rtc->lock);
	return ret;
}
'''
REGISTER = r'''
/* Only opt in on the audited board and explicit three-cell DT layout. */
static int a31_rtc_register_gauge_nvmem(struct platform_device *pdev,
                                        struct mt6397_rtc *rtc,
                                        struct resource *res)
{
	struct device_node *np = pdev->dev.of_node, *child;
	static const char * const names[] = { "fg_init", "fg_soc", "ext_32k" };
	struct nvmem_config cfg = {
		.name = "mtk_rtc_nvmem",
		.word_size = 1, .stride = 1, .size = 3,
		.reg_read = a31_rtc_nvram_read,
		.reg_write = a31_rtc_nvram_write,
		.priv = rtc,
	};
	u32 cells[2];
	unsigned int i;
	int ret;

	if (!np || !of_machine_is_compatible("samsung,a31") ||
	    !of_device_is_compatible(np, "mediatek,mt6358-rtc"))
		return 0;
	if (res->start != 0x588 || resource_size(res) != 0x3c)
		return -EINVAL;
	if (of_get_available_child_count(np) != ARRAY_SIZE(names))
		return -EINVAL;
	for (i = 0; i < ARRAY_SIZE(names); i++) {
		child = of_get_child_by_name(np, names[i]);
		if (!child)
			return -EINVAL;
		ret = of_device_is_available(child) ?
			of_property_read_u32_array(child, "reg", cells, 2) : -EINVAL;
		if (!ret && (cells[0] != i || cells[1] != 1 ||
		    of_property_count_u32_elems(child, "reg") != 2))
			ret = -EINVAL;
		if (!ret && i == 2) {
			ret = of_property_read_u32_array(child, "bits", cells, 2);
			if (!ret && (cells[0] != 6 || cells[1] != 1 ||
			    of_property_count_u32_elems(child, "bits") != 2))
				ret = -EINVAL;
		} else if (!ret && of_find_property(child, "bits", NULL)) {
			ret = -EINVAL;
		}
		of_node_put(child);
		if (ret)
			return ret;
	}
	return devm_rtc_nvmem_register(rtc->rtc_dev, &cfg);
}
'''
MOCK = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
typedef uint8_t u8;
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
struct mt6397_rtc { void *regmap; unsigned addr_base; int lock; };
static unsigned regs[3], reads,writes,triggers; static int locked, fail_read, fail_write, fail_trigger;
static void mutex_lock(int *p){(void)p; assert(!locked);locked=1;}
static void mutex_unlock(int *p){(void)p; assert(locked);locked=0;}
static unsigned index_of(unsigned reg){assert(reg==0x5a4 || reg==0x5aa || reg==0x5b8);return reg==0x5a4?0:reg==0x5aa?1:2;}
static int regmap_read(void *p,unsigned reg,unsigned *v){(void)p;assert(locked);reads++;if(fail_read)return -EIO;*v=regs[index_of(reg)];return 0;}
static int regmap_update_bits(void *p,unsigned reg,unsigned mask,unsigned value){(void)p;assert(locked && mask==0xff00 && index_of(reg)<2);writes++;if(fail_write)return -EIO;unsigned i=index_of(reg);regs[i]=(regs[i]&~mask)|(value&mask);return 0;}
static int mtk_rtc_write_trigger(struct mt6397_rtc *r){(void)r;assert(locked);triggers++;return fail_trigger?-ETIMEDOUT:0;}
'''
TEST = r'''
int main(void){struct mt6397_rtc rtc={.addr_base=0x588}; unsigned cases=0;
 for(unsigned offset=0;offset<5;offset++)for(unsigned len=0;len<5;len++)for(unsigned value=0;value<256;value++)
 for(fail_write=0;fail_write<2;fail_write++)for(fail_trigger=0;fail_trigger<2;fail_trigger++){
  u8 buf[5]={(u8)value}; regs[0]=0xab15;regs[1]=0xcd0e;regs[2]=0xa5c3;writes=triggers=0;
  int ret=a31_rtc_nvram_write(&rtc,offset,buf,len);
  int valid=offset<2 && len==1;
  int expected=offset>3 || len>3-offset?-EINVAL:!len?0:!valid?-EOPNOTSUPP:fail_write?-EIO:fail_trigger?-ETIMEDOUT:0;
  assert(ret==expected && !locked && writes==(unsigned)valid && triggers==(unsigned)(valid&&!fail_write));
  assert(regs[0]==(valid&&offset==0&&!fail_write?(value<<8)|0x15:0xab15));
  assert(regs[1]==(valid&&offset==1&&!fail_write?(value<<8)|0x0e:0xcd0e)); assert(regs[2]==0xa5c3); cases++;
 }
 for(unsigned offset=0;offset<5;offset++)for(unsigned len=0;len<5;len++)for(fail_read=0;fail_read<2;fail_read++){
  u8 buf[5]={0}; static const u8 expected[]={0xab,0xcd,0xc3};regs[0]=0xab15;regs[1]=0xcd0e;regs[2]=0xa5c3;reads=0;
  int ret=a31_rtc_nvram_read(&rtc,offset,buf,len);int invalid=offset>3 || len>3-offset;
  assert(ret==(invalid?-EINVAL:len&&fail_read?-EIO:0) && !locked);
  assert(reads==(invalid?0:len&&fail_read?1:len));if(!invalid&&!fail_read)for(unsigned i=0;i<len;i++)assert(buf[i]==expected[offset+i]);cases++;
 }
 printf("PASS: %u RTC NVMEM range, mask and error cases\n",cases);assert(cases==25650);return 0;
}
'''
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('output',type=Path);p.add_argument('reports',type=Path);a=p.parse_args()
 texts={}
 for f,h in PINS.items():
  d=(a.source/f).read_bytes();assert hashlib.sha256(d).hexdigest()==h,f;texts[f]=d.decode()
 donor=texts['donor/drivers/rtc/rtc-mt6397.c']; stock=texts['stock/rtc-mt6358.c']; native=texts['native/rtc.h'];src=texts['rtc-mt6397.c']
 for fragment in ('[SPARE_AL_HOU] = REG_FIELD(RTC_AL_HOU, 8, 15)','[SPARE_AL_MTH] = REG_FIELD(RTC_AL_MTH, 8, 15)','[SPARE_SPAR0] = REG_FIELD(RTC_SPAR0, 0, 7)'): assert fragment in donor
 for name,off in [('RTC_AL_HOU',0x24),('RTC_AL_MTH',0x2a),('RTC_SPAR0',0x38)]: assert int(re.search(r'^#define\s+'+name+r'\s+(0x[0-9a-f]+)',stock,re.M)[1],16)==off
 assert re.search(r'^#define\s+RTC_AL_SEC\s+0x0018',native,re.M)
 for name in ('initialization','state-of-charge'): assert 'nvmem_cell_get(&gauge->pdev->dev, "'+name+'")' in texts['donor/drivers/power/supply/mt6358-gauge.c']
 assert src.count('#include <linux/rtc.h>')==1;src=src.replace('#include <linux/rtc.h>','#include <linux/rtc.h>\n#include <linux/nvmem-provider.h>',1)
 anchor='static int mtk_rtc_probe(struct platform_device *pdev)';assert src.count(anchor)==1;src=src.replace(anchor,HELPERS+REGISTER+'\n'+anchor,1)
 anchor='\treturn devm_rtc_register_device(rtc->rtc_dev);';assert src.count(anchor)==1;src=src.replace(anchor,'\tret = a31_rtc_register_gauge_nvmem(pdev, rtc, res);\n\tif (ret)\n\t\treturn ret;\n\treturn devm_rtc_register_device(rtc->rtc_dev);',1)
 a.reports.mkdir(parents=True,exist_ok=True);c=a.reports/'nvmem-test.c';e=a.reports/'nvmem-test';c.write_text(MOCK+HELPERS+TEST);subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(c),'-o',str(e)],check=True);r=subprocess.run([str(e.resolve())],capture_output=True,text=True,check=True);e.unlink();(a.reports/'nvmem-test.log').write_text(r.stdout);a.output.write_text(src)
 (a.reports/'contract.json').write_text(json.dumps({'source_pins':PINS,'host_cases':25650,'stock_absolute_registers':['0x5a4','0x5aa','0x5b8'],'board_scoped_registration':True,'gauge_single_byte_write_only':True,'spar0_write_allowed':False,'hardware_verified':False,'flashable':False},indent=2)+'\n')
if __name__=='__main__': main()
