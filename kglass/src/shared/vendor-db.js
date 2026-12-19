/**
 * KGlass Hardware & Driver - Official Vendor Driver Link Database
 * Author: K总
 *
 * Strictly official HTTPS manufacturer driver portals.
 * Zero affiliate parameters, zero redirectors, zero third-party mirrors.
 */

'use strict';

const OFFICIAL_VENDORS = [
  // GPU Vendors
  {
    id: 'nvidia',
    vendorName: 'NVIDIA',
    categories: ['gpu'],
    pciVenIds: ['10DE'],
    keywords: ['nvidia', 'geforce', 'rtx', 'gtx', 'quadro', 'tesla'],
    links: [
      {
        labelZh: 'NVIDIA 官方驱动下载',
        labelEn: 'NVIDIA Official Drivers',
        url: 'https://www.nvidia.com/en-us/drivers/',
        noteZh: 'GeForce / Studio / RTX 官方驱动',
        noteEn: 'GeForce / Studio / RTX official downloads'
      },
      {
        labelZh: 'NVIDIA 中文驱动中心',
        labelEn: 'NVIDIA Drivers (CN)',
        url: 'https://www.nvidia.cn/drivers/lookup/',
        noteZh: '中国区官网直连',
        noteEn: 'Official China portal'
      }
    ]
  },
  {
    id: 'amd-gpu',
    vendorName: 'AMD Radeon',
    categories: ['gpu'],
    pciVenIds: ['1002'],
    keywords: ['amd', 'radeon', 'rx ', 'firepro', 'ati'],
    links: [
      {
        labelZh: 'AMD 显卡与芯片组官方驱动',
        labelEn: 'AMD Drivers & Support',
        url: 'https://www.amd.com/en/support/download/drivers.html',
        noteZh: 'Radeon Adrenalin / Pro 官方驱动',
        noteEn: 'Radeon Adrenalin & Pro official drivers'
      }
    ]
  },
  {
    id: 'intel-gpu',
    vendorName: 'Intel Graphics',
    categories: ['gpu'],
    pciVenIds: ['8086'],
    keywords: ['intel', 'arc', 'iris', 'uhd graphics', 'hd graphics'],
    links: [
      {
        labelZh: 'Intel 显卡官方驱动中心',
        labelEn: 'Intel Graphics Drivers',
        url: 'https://www.intel.com/content/www/us/en/download-center/home.html',
        noteZh: 'Intel Arc / Iris Xe / UHD 核显驱动',
        noteEn: 'Intel Arc, Iris Xe & UHD Graphics'
      }
    ]
  },

  // CPU & Chipset Vendors
  {
    id: 'intel-cpu',
    vendorName: 'Intel',
    categories: ['cpu', 'motherboard'],
    pciVenIds: ['8086'],
    keywords: ['intel', 'core', 'xeon', 'pentium', 'celeron', 'genuineintel'],
    links: [
      {
        labelZh: 'Intel 芯片组与驱动程序支持助理',
        labelEn: 'Intel Driver & Support Assistant',
        url: 'https://www.intel.com/content/www/us/en/support/detect.html',
        noteZh: '官方芯片组、核显、网卡与管理引擎驱动',
        noteEn: 'Official chipset, graphics, Wi-Fi & ME drivers'
      }
    ]
  },
  {
    id: 'amd-cpu',
    vendorName: 'AMD',
    categories: ['cpu', 'motherboard'],
    pciVenIds: ['1022'],
    keywords: ['amd', 'ryzen', 'epyc', 'athlon', 'threadripper', 'authenticamd'],
    links: [
      {
        labelZh: 'AMD Ryzen 芯片组官方驱动',
        labelEn: 'AMD Ryzen & Chipset Drivers',
        url: 'https://www.amd.com/en/support/download/drivers.html',
        noteZh: 'AM4 / AM5 / TR 芯片组与处理器官方支持',
        noteEn: 'Official AM4/AM5 chipset & processor support'
      }
    ]
  },
  {
    id: 'qualcomm-cpu',
    vendorName: 'Qualcomm',
    categories: ['cpu', 'network'],
    pciVenIds: ['17CB', '168C', '5143'],
    keywords: ['qualcomm', 'snapdragon', 'atheros', 'fastconnect'],
    links: [
      {
        labelZh: 'Qualcomm 官方支持中心',
        labelEn: 'Qualcomm Support Portal',
        url: 'https://www.qualcomm.com/support',
        noteZh: 'Snapdragon / Wi-Fi 无线芯片官方支持',
        noteEn: 'Snapdragon & FastConnect wireless support'
      }
    ]
  },

  // Network Vendors
  {
    id: 'intel-net',
    vendorName: 'Intel Network',
    categories: ['network'],
    pciVenIds: ['8086'],
    keywords: ['intel', 'wi-fi', 'ax200', 'ax201', 'ax210', 'ax211', 'be200', 'i225', 'i226', 'i219', 'killer'],
    links: [
      {
        labelZh: 'Intel 无线与以太网卡官方驱动',
        labelEn: 'Intel Wireless & Ethernet Drivers',
        url: 'https://www.intel.com/content/www/us/en/download-center/home.html',
        noteZh: 'Intel Wi-Fi 6E/7、蓝牙及 I225/I226 有线网卡',
        noteEn: 'Intel Wi-Fi 6E/7, Bluetooth & Ethernet drivers'
      }
    ]
  },
  {
    id: 'realtek',
    vendorName: 'Realtek',
    categories: ['network', 'motherboard'],
    pciVenIds: ['10EC'],
    keywords: ['realtek', 'rtl8125', 'rtl8111', 'rtl8852', 'rtl8822', 'gaming gbe', 'pcie gbe', '2.5gbe'],
    links: [
      {
        labelZh: 'Realtek 瑞昱官方下载中心',
        labelEn: 'Realtek Official Downloads',
        url: 'https://www.realtek.com/Download/Index?cate_id=194&menu_id=297',
        noteZh: '有线网卡 (PCIe/USB) 与声卡官方驱动',
        noteEn: 'Official Ethernet, Wi-Fi & Audio drivers'
      }
    ]
  },
  {
    id: 'mediatek',
    vendorName: 'MediaTek',
    categories: ['network'],
    pciVenIds: ['14C3'],
    keywords: ['mediatek', 'mt7921', 'mt7922', 'mt7925', 'rz616', 'rz608', 'filogic'],
    links: [
      {
        labelZh: 'MediaTek 官网支持',
        labelEn: 'MediaTek Official Support',
        url: 'https://www.mediatek.com/products/connectivity-and-networking/broadband-wifi',
        noteZh: '通常推荐通过 Windows Update 或主板官网获取最新驱动',
        noteEn: 'Recommended via Windows Update or OEM portal'
      }
    ]
  },
  {
    id: 'broadcom',
    vendorName: 'Broadcom',
    categories: ['network'],
    pciVenIds: ['14E4'],
    keywords: ['broadcom', 'netxtreme', 'bcm'],
    links: [
      {
        labelZh: 'Broadcom 官方支持下载',
        labelEn: 'Broadcom Support Downloads',
        url: 'https://www.broadcom.com/support/download-search',
        noteZh: '企业级与板载网卡官方驱动',
        noteEn: 'Official Broadcom network drivers'
      }
    ]
  },

  // Storage Vendors
  {
    id: 'samsung-storage',
    vendorName: 'Samsung',
    categories: ['storage'],
    pciVenIds: ['144D'],
    keywords: ['samsung', '980 pro', '990 pro', '970 evo', 'pm9a1', 'mzvl', 'mz-'],
    links: [
      {
        labelZh: 'Samsung Magician 与 NVMe 官方工具',
        labelEn: 'Samsung SSD Software & Drivers',
        url: 'https://semiconductor.samsung.com/consumer-storage/support/tools/',
        noteZh: '三星固态硬盘固件升级与健康管理',
        noteEn: 'Samsung Magician firmware & NVMe tools'
      }
    ]
  },
  {
    id: 'wd-sandisk',
    vendorName: 'Western Digital / SanDisk',
    categories: ['storage'],
    pciVenIds: ['15B7', '1B96'],
    keywords: ['wd', 'western digital', 'wd_black', 'sn850', 'sn770', 'sn580', 'sandisk'],
    links: [
      {
        labelZh: 'WD / SanDisk 仪表板与固件官网',
        labelEn: 'WD / SanDisk Official Support',
        url: 'https://support-en.sandisk.com/app/products/downloads/softwaredownloads',
        noteZh: '西数/闪迪固态硬盘固件与监控工具',
        noteEn: 'Official Dashboard & SSD firmware updates'
      }
    ]
  },
  {
    id: 'crucial-micron',
    vendorName: 'Crucial / Micron',
    categories: ['storage', 'memory'],
    pciVenIds: ['1344', 'C0A9'],
    keywords: ['crucial', 'micron', 'ct1000', 'ct2000', 'p3 plus', 'p5 plus', 't500', 't700'],
    links: [
      {
        labelZh: 'Crucial Storage Executive 官网',
        labelEn: 'Crucial SSD Firmware & Tools',
        url: 'https://www.crucial.com/support/storage-executive',
        noteZh: '英睿达/镁光 SSD 固件与优化工具',
        noteEn: 'Official Crucial SSD firmware & diagnostics'
      }
    ]
  },
  {
    id: 'kingston',
    vendorName: 'Kingston',
    categories: ['storage', 'memory'],
    pciVenIds: ['2646'],
    keywords: ['kingston', 'kc3000', 'fury', 'nv2', 'nv3', 'snv2'],
    links: [
      {
        labelZh: 'Kingston SSD Manager 官网',
        labelEn: 'Kingston SSD Manager',
        url: 'https://www.kingston.com/en/support/technical/ssdmanager',
        noteZh: '金士顿固态硬盘固件与健康检查',
        noteEn: 'Official Kingston firmware & health tool'
      }
    ]
  },
  {
    id: 'skhynix-solidigm',
    vendorName: 'SK hynix / Solidigm',
    categories: ['storage', 'memory'],
    pciVenIds: ['1C5C', '025E'],
    keywords: ['sk hynix', 'hynix', 'p41', 'p31', 'bc711', 'solidigm', 'p44 pro'],
    links: [
      {
        labelZh: 'SK hynix / Solidigm 官网支持',
        labelEn: 'SK hynix SSD Download Center',
        url: 'https://ssd.skhynix.com/download/',
        noteZh: '海力士固态驱动与固件工具',
        noteEn: 'Official NVMe driver & Drive Manager'
      }
    ]
  },
  {
    id: 'kioxia',
    vendorName: 'KIOXIA',
    categories: ['storage'],
    pciVenIds: ['1E0F'],
    keywords: ['kioxia', 'exceria', 'toshiba', 'kbg', 'kxg'],
    links: [
      {
        labelZh: 'KIOXIA 铠侠 SSD Utility 官网',
        labelEn: 'KIOXIA SSD Utility',
        url: 'https://personal.kioxia.com/en-us/software/ssd-utility.html',
        noteZh: '铠侠固态硬盘固件与健康管理',
        noteEn: 'Official KIOXIA SSD firmware & utility'
      }
    ]
  },

  // Motherboard & OEM Vendors
  {
    id: 'asus',
    vendorName: 'ASUS / ROG',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['asus', 'asustek', 'rog', 'tuf gaming', 'prime ', 'proart'],
    links: [
      {
        labelZh: '华硕 ASUS 官方驱动与 BIOS 下载中心',
        labelEn: 'ASUS Official Download Center',
        url: 'https://www.asus.com/support/download-center/',
        noteZh: '主板芯片组、BIOS、网卡与声卡官方驱动',
        noteEn: 'Official motherboard BIOS & drivers'
      }
    ]
  },
  {
    id: 'msi',
    vendorName: 'MSI',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['msi', 'micro-star', 'meg ', 'mpg ', 'mag ', 'pro b', 'pro z'],
    links: [
      {
        labelZh: '微星 MSI 官方驱动与支持中心',
        labelEn: 'MSI Official Support Center',
        url: 'https://www.msi.com/support/download',
        noteZh: '微星主板 BIOS、芯片组及板载设备驱动',
        noteEn: 'Official MSI BIOS, chipset & onboard drivers'
      }
    ]
  },
  {
    id: 'gigabyte',
    vendorName: 'GIGABYTE / AORUS',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['gigabyte', 'aorus'],
    links: [
      {
        labelZh: '技嘉 GIGABYTE 官方下载中心',
        labelEn: 'GIGABYTE Official Support',
        url: 'https://www.gigabyte.com/Support',
        noteZh: '技嘉/雕牌主板 BIOS 与官方驱动',
        noteEn: 'Official GIGABYTE / AORUS BIOS & drivers'
      }
    ]
  },
  {
    id: 'asrock',
    vendorName: 'ASRock',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['asrock', 'taichi', 'steel legend', 'phantom gaming'],
    links: [
      {
        labelZh: '华擎 ASRock 官方支持与下载',
        labelEn: 'ASRock Official Downloads',
        url: 'https://www.asrock.com/support/index.asp',
        noteZh: '华擎主板 BIOS 与板载驱动',
        noteEn: 'Official ASRock BIOS & driver downloads'
      }
    ]
  },
  {
    id: 'lenovo',
    vendorName: 'Lenovo / ThinkPad',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['lenovo', 'thinkpad', 'legion', 'ideapad', 'yoga'],
    links: [
      {
        labelZh: '联想 Lenovo 官方驱动下载中心',
        labelEn: 'Lenovo Official PC Support',
        url: 'https://pcsupport.lenovo.com/',
        noteZh: 'ThinkPad / 拯救者 / 小新整机官方驱动与 BIOS',
        noteEn: 'Official Lenovo BIOS & full driver suite'
      }
    ]
  },
  {
    id: 'dell',
    vendorName: 'Dell / Alienware',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['dell', 'alienware', 'optiplex', 'latitude', 'xps'],
    links: [
      {
        labelZh: '戴尔 Dell 官方驱动与下载',
        labelEn: 'Dell Official Drivers & Downloads',
        url: 'https://www.dell.com/support/home/en-us?app=drivers',
        noteZh: '支持服务标签识别官方全套驱动',
        noteEn: 'Official Dell BIOS & driver catalog'
      }
    ]
  },
  {
    id: 'hp',
    vendorName: 'HP',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['hewlett-packard', 'hp inc', 'hp ', 'omen', 'elitebook', 'probook', 'victus'],
    links: [
      {
        labelZh: '惠普 HP 官方软件与驱动程序',
        labelEn: 'HP Software & Drivers',
        url: 'https://support.hp.com/us-en/drivers',
        noteZh: '惠普整机与笔记本官方驱动下载',
        noteEn: 'Official HP drivers & firmware'
      }
    ]
  },
  {
    id: 'acer',
    vendorName: 'Acer',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['acer', 'predator', 'nitro', 'swift'],
    links: [
      {
        labelZh: '宏碁 Acer 官方驱动下载',
        labelEn: 'Acer Drivers & Manuals',
        url: 'https://www.acer.com/us-en/support/drivers-and-manuals',
        noteZh: '宏碁笔记本与台式机官方驱动',
        noteEn: 'Official Acer drivers & BIOS'
      }
    ]
  },
  {
    id: 'microsoft-surface',
    vendorName: 'Microsoft',
    categories: ['motherboard'],
    pciVenIds: [],
    keywords: ['microsoft corporation', 'surface'],
    links: [
      {
        labelZh: 'Microsoft Surface 官方驱动与固件',
        labelEn: 'Microsoft Surface Drivers & Firmware',
        url: 'https://support.microsoft.com/en-us/surface/download-drivers-and-firmware-for-surface-09bb2e09-2a4b-cb69-0951-078a7739e120',
        noteZh: 'Surface 官方固件与驱动合集',
        noteEn: 'Official Surface driver & firmware packs'
      }
    ]
  },
  {
    id: 'colorful',
    vendorName: 'Colorful 七彩虹',
    categories: ['motherboard', 'gpu'],
    pciVenIds: [],
    keywords: ['colorful', 'igame', 'cvn'],
    links: [
      {
        labelZh: '七彩虹 Colorful 官方下载中心',
        labelEn: 'Colorful Official Downloads',
        url: 'https://en.colorful.cn/en/home/download',
        noteZh: '七彩虹主板 BIOS 与显卡官方支持',
        noteEn: 'Official Colorful BIOS & driver portal'
      }
    ]
  }
];

/**
 * Extract 4-hex PCI Vendor ID from a Windows PNPDeviceID string.
 * e.g. "PCI\VEN_10DE&DEV_2684&SUBSYS_..." -> "10DE"
 */
function extractPciVendorId(pnpDeviceId) {
  if (!pnpDeviceId || typeof pnpDeviceId !== 'string') return '';
  const match = pnpDeviceId.toUpperCase().match(/VEN_([0-9A-F]{4})/);
  return match ? match[1] : '';
}

/**
 * Match official vendor driver portals for a given hardware category and descriptors.
 */
function matchVendorLinks(category, descriptors = [], pnpDeviceId = '') {
  const hay = descriptors
    .filter(Boolean)
    .map((s) => String(s).toLowerCase())
    .join(' ');
  const pciVen = extractPciVendorId(pnpDeviceId);

  const matched = [];
  const seenUrls = new Set();

  for (const vendor of OFFICIAL_VENDORS) {
    if (category && !vendor.categories.includes(category)) continue;

    const venMatch = pciVen && vendor.pciVenIds.includes(pciVen);
    const kwMatch = vendor.keywords.some((kw) => hay.includes(kw));

    if (venMatch || kwMatch) {
      for (const link of vendor.links) {
        if (!seenUrls.has(link.url)) {
          seenUrls.add(link.url);
          matched.push({
            vendorId: vendor.id,
            vendorName: vendor.vendorName,
            category,
            ...link
          });
        }
      }
    }
  }

  return matched;
}

/**
 * Build a deduplicated catalog of matched official vendor links across the whole detected hardware profile.
 */
function buildMatchedVendorCatalog(hw) {
  if (!hw || typeof hw !== 'object') return [];

  const entries = [];
  const seen = new Set();

  const pushMatches = (category, deviceLabel, matches) => {
    for (const m of matches) {
      const key = `${category}|${m.url}`;
      if (seen.has(key)) continue;
      seen.add(key);
      entries.push({
        ...m,
        deviceLabel: deviceLabel || m.vendorName
      });
    }
  };

  for (const cpu of hw.cpu || []) {
    pushMatches('cpu', cpu.name, matchVendorLinks('cpu', [cpu.name, cpu.manufacturer]));
  }
  for (const gpu of hw.gpu || []) {
    pushMatches('gpu', gpu.name, matchVendorLinks('gpu', [gpu.name, gpu.vendor, gpu.videoProcessor], gpu.pnpDeviceId));
  }
  if (hw.motherboard) {
    const mbLabel = [hw.motherboard.manufacturer, hw.motherboard.product].filter(Boolean).join(' ');
    pushMatches(
      'motherboard',
      mbLabel,
      matchVendorLinks('motherboard', [
        hw.motherboard.manufacturer,
        hw.motherboard.product,
        hw.system && hw.system.manufacturer,
        hw.system && hw.system.model
      ])
    );
  }
  for (const nic of hw.network || []) {
    pushMatches(
      'network',
      nic.description || nic.name,
      matchVendorLinks('network', [nic.description, nic.name, nic.driverProvider], nic.pnpDeviceId)
    );
  }
  for (const disk of (hw.storage && hw.storage.disks) || []) {
    pushMatches('storage', disk.model, matchVendorLinks('storage', [disk.model, disk.manufacturer]));
  }

  return entries;
}

/**
 * Strict allowlist check before opening any external URL in the system browser.
 * Guarantees only curated HTTPS official vendor domains or Microsoft support URLs can open.
 */
const ALLOWED_HOSTS = new Set([
  'www.nvidia.com',
  'www.nvidia.cn',
  'www.amd.com',
  'www.intel.com',
  'www.qualcomm.com',
  'www.realtek.com',
  'www.mediatek.com',
  'www.broadcom.com',
  'semiconductor.samsung.com',
  'support-en.sandisk.com',
  'www.crucial.com',
  'www.kingston.com',
  'ssd.skhynix.com',
  'personal.kioxia.com',
  'www.asus.com',
  'www.msi.com',
  'www.gigabyte.com',
  'www.asrock.com',
  'pcsupport.lenovo.com',
  'www.dell.com',
  'support.hp.com',
  'www.acer.com',
  'support.microsoft.com',
  'catalog.update.microsoft.com',
  'en.colorful.cn'
]);

function isAllowedOfficialUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== 'string') return false;
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== 'https:') return false;
    return ALLOWED_HOSTS.has(parsed.hostname.toLowerCase());
  } catch {
    return false;
  }
}

module.exports = {
  OFFICIAL_VENDORS,
  ALLOWED_HOSTS,
  extractPciVendorId,
  matchVendorLinks,
  buildMatchedVendorCatalog,
  isAllowedOfficialUrl
};
