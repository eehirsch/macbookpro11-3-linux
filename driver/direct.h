// SPDX-License-Identifier: GPL-2.0-only
// Included in a private build of apple-gmux for one opt-in boot.
// No EFI calls, port power writes, clock changes or live GPU driver reload.
#include <linux/dmi.h>

static bool direct;
module_param(direct, bool, 0);
static bool panel_ready;
module_param(panel_ready, bool, 0444);

static bool trial_board(void)
{
	return direct && dmi_match(DMI_SYS_VENDOR, "Apple Inc.") &&
		dmi_match(DMI_PRODUCT_NAME, "MacBookPro11,3") &&
		dmi_match(DMI_BOARD_NAME, "Mac-2BD1B31983FE1663");
}

/* Haswell DDI A shares two lanes with DDI E. Preflight *before* the
 * i915 driver first enumerates available modes. See intel_display_regs.h,
 * intel_ddi_max_lanes(), and the Haswell Retina 11,5 four-lane quirk.
 * Only change A bit 4, only with A and E disabled, verify the full value.
 */
#define HSW_CTL_A 0x64000
#define HSW_CTL_E 0x64400
#define HSW_ENABLE BIT(31)
#define HSW_FOUR BIT(4)
#define HSW_DETECTED BIT(0)

static int trial_lanes(void)
{
	struct pci_dev *ig;
	void __iomem *bar;
	u32 a, e, after;
	int ret = -ENODEV;

	ig = pci_get_domain_bus_and_slot(0, 0, PCI_DEVFN(2, 0));
	if (!ig)
		return ret;
	if (!device_trylock(&ig->dev))
		goto put;
	if (ig->vendor != 0x8086 || ig->device != 0x0d26 ||
	    ig->subsystem_vendor != 0x106b || ig->subsystem_device != 0x012f ||
	    ig->dev.driver || ig->current_state != PCI_D0 ||
	    !(pci_resource_flags(ig, 0) & IORESOURCE_MEM) ||
	    pci_resource_len(ig, 0) != 0x400000)
		goto unlock;

	ret = pci_enable_device_mem(ig);
	if (ret)
		goto unlock;
	ret = pci_request_region(ig, 0, KBUILD_MODNAME);
	if (ret)
		goto disable;
	ret = -EIO;
	bar = pci_iomap_range(ig, 0, HSW_CTL_A, PAGE_SIZE);
	if (!bar)
		goto release;
	a = ioread32(bar);
	e = ioread32(bar + HSW_CTL_E - HSW_CTL_A);
	pr_info("Haswell disabled-port check A=%#x E=%#x\n", a, e);
	if ((a | e) & HSW_ENABLE || !(a & HSW_DETECTED) ||
	    ioread32(bar) != a || ioread32(bar + HSW_CTL_E - HSW_CTL_A) != e)
		goto unmap;
	if (!(a & HSW_FOUR))
		iowrite32(a | HSW_FOUR, bar);
	after = ioread32(bar);
	pr_info("Haswell DDI A readback %#x\n", after);
	if (after == (a | HSW_FOUR) && ioread32(bar + HSW_CTL_E - HSW_CTL_A) == e)
		ret = 0;
unmap:
	pci_iounmap(ig, bar);
release:
	pci_release_region(ig, 0);
disable:
	pci_disable_device(ig);
unlock:
	device_unlock(&ig->dev);
put:
	pci_dev_put(ig);
	return ret;
}

static void trial_panel(struct apple_gmux_data *g, u8 major, u8 minor, u8 rel)
{
	int err, i;
	u8 ddc = gmux_read8(g, GMUX_PORT_SWITCH_DDC);
	u8 panel = gmux_read8(g, GMUX_PORT_SWITCH_DISPLAY);

	pr_info("Internal selectors before trial: DDC=%u display=%u\n", ddc, panel);
	if (!trial_board() || g->config != &apple_gmux_index ||
	    major != 4 || minor != 0 || rel != 8 || panel != 3 ||
	    (ddc != 2 && ddc != 1) || !g->bdev) {
		pr_err("Unexpected GMUX, panel state or backlight. Skipping handoff\n");
		return;
	}
	err = trial_lanes();
	if (err) {
		pr_err("Intel preflight stopped: %d\n", err);
		return;
	}
	/* Use the driver's serialized indexed access and retain its resume
	 * state. Do not reroute external connectors or touch power controls. */
	gmux_write8(g, GMUX_PORT_SWITCH_DDC, 1);
	gmux_write8(g, GMUX_PORT_SWITCH_DISPLAY, 2);
	for (i = 0; i < 20; i++) {
		msleep(25);
		if (gmux_read8(g, GMUX_PORT_SWITCH_DDC) == 1 &&
		    gmux_read8(g, GMUX_PORT_SWITCH_DISPLAY) == 2) {
			g->switch_state_display = VGA_SWITCHEROO_IGD;
			g->switch_state_ddc = VGA_SWITCHEROO_IGD;
			panel_ready = true;
			pr_info("Intel internal display routing verified before i915\n");
			return;
		}
	}
	pr_err("GMUX did not confirm Intel routing. No i915 load permitted\n");
}
