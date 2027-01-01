import { Activity, Bell, BookOpen, ClipboardCheck, Eye, FileText, Megaphone, Lightbulb, Newspaper, Radio, CalendarDays, CandlestickChart, Coins, Layers, LayoutDashboard, LineChart, PieChart, ReceiptText, Settings, Sigma, Wallet, type LucideIcon } from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** The icon tile's colour, as in the iOS Settings list. */
  tint: string;
}

// The phone's tab bar shows the first four.
export const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Trading",
    items: [
      { href: "/report", label: "Aaj Ka Report", icon: Newspaper, tint: "bg-[#007aff]" },
      { href: "/ideas", label: "Ideas", icon: Lightbulb, tint: "bg-[#ff9500]" },
      { href: "/plan", label: "Trade Plan", icon: ClipboardCheck, tint: "bg-[#34c759]" },
      { href: "/monitor", label: "Live Monitor", icon: Radio, tint: "bg-[#ff2d55]" },
      { href: "/journal", label: "Journal", icon: BookOpen, tint: "bg-[#af52de]" },
      { href: "/watchlist", label: "Watchlist", icon: Eye, tint: "bg-[#5856d6]" },
      { href: "/news", label: "News", icon: Megaphone, tint: "bg-[#30b0c7]" },
      { href: "/pdf", label: "PDF Reports", icon: FileText, tint: "bg-[#ff3b30]" },
    ],
  },
  {
    group: "My money",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, tint: "bg-[#007aff]" },
      { href: "/portfolio", label: "Portfolio", icon: Wallet, tint: "bg-[#5856d6]" },
      { href: "/positions", label: "Positions", icon: Layers, tint: "bg-[#34c759]" },
      { href: "/orders", label: "Orders", icon: ReceiptText, tint: "bg-[#ff9500]" },
      { href: "/performance", label: "Performance", icon: CalendarDays, tint: "bg-[#af52de]" },
    ],
  },
  {
    group: "Research",
    items: [
      { href: "/market", label: "Market", icon: LineChart, tint: "bg-[#34c759]" },
      { href: "/stocks", label: "Stocks", icon: CandlestickChart, tint: "bg-[#007aff]" },
      { href: "/etfs", label: "ETFs", icon: Coins, tint: "bg-[#ff9500]" },
      { href: "/options", label: "Options", icon: Sigma, tint: "bg-[#af52de]" },
      { href: "/diversify", label: "Diversify", icon: PieChart, tint: "bg-[#30b0c7]" },
    ],
  },
  {
    group: "Admin",
    items: [
      { href: "/notifications", label: "Notifications", icon: Bell, tint: "bg-[#ff2d55]" },
      { href: "/system", label: "Data & system", icon: Activity, tint: "bg-[#8e8e93]" },
      { href: "/settings", label: "Settings", icon: Settings, tint: "bg-[#8e8e93]" },
    ],
  },
];

export const ALL_NAV = NAV.flatMap((g) => g.items);

export const isActive = (pathname: string, href: string) => pathname.startsWith(href);
