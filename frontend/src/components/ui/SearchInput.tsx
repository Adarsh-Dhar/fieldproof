import { forwardRef, type InputHTMLAttributes } from "react";
import { Search } from "lucide-react";
import Input from "./Input";

export default forwardRef<HTMLInputElement,
  InputHTMLAttributes<HTMLInputElement>>(function SearchInput(
    { className = "", ...rest }, ref) {
  return (
    <div className={`ui-search ${className}`}>
      <Search size={15} aria-hidden />
      <Input ref={ref} type="search" {...rest} />
    </div>
  );
});
